from __future__ import annotations

import json
import re
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.models import DealType, Listing
from app.scrapers.base import (
    BaseScraper,
    classify_property_type,
    clean_whitespace,
    extract_int_before,
    make_uid,
    parse_brl_price,
    parse_float_area,
    parse_usable_area,
)


class PraediumScraper(BaseScraper):
    """
    Scraper reutilizável para imobiliárias de Maringá na plataforma Praedium
    (ex: Soma Soluções Imobiliárias — somaimob.com.br).
    Combina os cards HTML (div.thumbnail_one) com os blocos JSON-LD Product da página.
    """

    def _build_urls(
        self, deal_types: list[DealType], property_types: list[str], max_pages: int
    ) -> list[tuple[str, DealType]]:
        base = self.source.base_url.rstrip("/")
        want_apt = not property_types or "apartamento" in property_types
        want_house = not property_types or "casa" in property_types
        want_sobrado = not property_types or "sobrado" in property_types
        want_other = any(t in property_types for t in ("terreno", "comercial"))

        paths: list[tuple[str, DealType]] = []
        for deal in deal_types:
            slug = "a-venda" if deal == "venda" else "para-alugar"
            if want_apt:
                paths.append((f"{base}/apartamento/{slug}/maringa-pr", deal))
            if want_house:
                paths.append((f"{base}/casa/{slug}/maringa-pr", deal))
            if want_sobrado:
                paths.append((f"{base}/sobrado/{slug}/maringa-pr", deal))
            if want_other or not paths:
                paths.append((f"{base}/imoveis/{slug}/maringa-pr", deal))

        urls: list[tuple[str, DealType]] = []
        for u, deal in paths:
            for page in range(1, max(1, max_pages) + 1):
                urls.append((u if page == 1 else f"{u}?pagina={page}", deal))
        return urls

    async def scrape(
        self,
        client: httpx.AsyncClient,
        deal_types: list[DealType],
        property_types: list[str],
        max_pages: int = 2,
    ) -> list[Listing]:
        results: list[Listing] = []
        seen: set[str] = set()

        for url, deal in self._build_urls(deal_types, property_types, max_pages):
            try:
                html_text = await self.fetch_html(client, url)
            except Exception:
                continue

            items = self._parse_page(html_text, deal)
            if not items:
                continue
            for item in items:
                if item.uid not in seen:
                    seen.add(item.uid)
                    results.append(item)

        return results

    def _parse_page(self, html_text: str, deal: DealType) -> list[Listing]:
        # Step 1: Parse JSON-LD Product blocks (Praedium often embeds raw newlines in descriptions -> strict=False)
        ld_map: dict[str, dict[str, Any]] = {}
        for raw in re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text,
            re.S | re.I,
        ):
            try:
                obj = json.loads(raw, strict=False)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            t = obj.get("@type")
            is_product = t == "Product" or (isinstance(t, list) and "Product" in t)
            if not is_product:
                continue
            offers = obj.get("offers") if isinstance(obj.get("offers"), dict) else {}
            u = clean_whitespace(str(offers.get("url") or obj.get("url") or ""))
            if u:
                ld_map[self.abs_url(u)] = obj

        # Step 2: Parse HTML cards (div.thumbnail_one) and enrich with JSON-LD
        soup = BeautifulSoup(html_text, "lxml")
        listings: list[Listing] = []
        seen_urls: set[str] = set()

        for card in soup.select("div.thumbnail_one"):
            a = card.select_one('a[href*="/imovel/"]')
            if not a:
                continue
            href = a.get("href", "").strip()
            if not href:
                continue
            full_url = self.abs_url(href)
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            ld = ld_map.get(full_url, {})
            raw_text = clean_whitespace(card.get_text(" | ", strip=True))
            listings.append(self._build_listing(full_url, deal, ld, card_text=raw_text, card=card))

        # Step 3: Fallback for any JSON-LD entries not found in div.thumbnail_one
        for full_url, ld in ld_map.items():
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            listings.append(self._build_listing(full_url, deal, ld, card_text="", card=None))

        return listings

    def _build_listing(
        self,
        full_url: str,
        deal: DealType,
        ld: dict[str, Any],
        card_text: str,
        card: Any,
    ) -> Listing:
        m_id = re.search(r"-id-(\d+)", full_url)
        ext_id = m_id.group(1) if m_id else full_url.rstrip("/").split("/")[-1]

        offers = ld.get("offers") if isinstance(ld.get("offers"), dict) else {}
        price = parse_brl_price(offers.get("price"))
        if price is None and card_text:
            m_price = re.search(r"R\$\s*[\d\.,]+", card_text)
            price = parse_brl_price(m_price.group(0)) if m_price else None
        price_text = f"R$ {price:,.0f}".replace(",", ".") if price else "Sob consulta"

        addr = ld.get("address") if isinstance(ld.get("address"), dict) else {}
        city = clean_whitespace(str(addr.get("addressLocality") or "Maringá"))
        street_addr = clean_whitespace(str(addr.get("streetAddress") or ""))
        neighborhood = ""
        if street_addr:
            neighborhood = clean_whitespace(re.sub(r",?\s*Maring[áa]\s*[-/]\s*PR.*$", "", street_addr, flags=re.I))
        if not neighborhood and card_text:
            m_neigh = re.search(r"(?:\|\s*)([^|]{2,60}),\s*Maring[áa]\s*[-/]\s*PR", card_text, re.I)
            if m_neigh:
                neighborhood = clean_whitespace(m_neigh.group(1))

        title = clean_whitespace(str(ld.get("name") or ""))
        if not title and card_text:
            parts = [clean_whitespace(p) for p in card_text.split("|") if clean_whitespace(p)]
            title = parts[1] if len(parts) > 1 else (parts[0] if parts else "Imóvel em Maringá")
        if not title:
            title = "Imóvel em Maringá"

        description = clean_whitespace(str(ld.get("description") or ""))

        bedrooms = self._to_int(ld.get("numberOfBedrooms"))
        if bedrooms is None and card_text:
            bedrooms = extract_int_before(card_text, r"quartos?")

        bathrooms = self._to_int(ld.get("numberOfBathroomsTotal"))
        if bathrooms is None and card_text:
            bathrooms = extract_int_before(card_text, r"banheiros?")

        suites = extract_int_before(card_text, r"su[íi]tes?") if card_text else None
        parking = extract_int_before(card_text, r"vagas?") if card_text else None
        if parking is None and description:
            parking = extract_int_before(description, r"vagas?")

        # No Praedium, o spec <li> e o slug "-XXm2-" representam área útil; na descrição, só aceitar área útil/privativa
        area_m2 = None
        if card is not None:
            for li in card.select("li"):
                li_txt = clean_whitespace(li.get_text(" ", strip=True))
                if re.search(r"\d\s*m(?:²|2)", li_txt, re.I) and not re.search(r"\b(?:total|terreno)\b", li_txt, re.I):
                    area_m2 = parse_float_area(li_txt)
                    if area_m2 is not None:
                        break
        if area_m2 is None:
            m_slug_area = re.search(r"-(\d+(?:[\.,]\d+)?)m2\b", full_url, re.I)
            if m_slug_area:
                area_m2 = parse_float_area(f"{m_slug_area.group(1)} m²")
        if area_m2 is None and description:
            area_m2 = parse_usable_area(description)

        image_url = ""
        ld_img = ld.get("image")
        if isinstance(ld_img, str):
            image_url = ld_img
        elif isinstance(ld_img, list) and ld_img and isinstance(ld_img[0], str):
            image_url = ld_img[0]
        elif card is not None:
            img = card.find("img")
            if img:
                image_url = img.get("src") or img.get("data-src") or ""

        prop_type = classify_property_type(f"{title} {full_url}")
        uid = make_uid(self.source.id, ext_id or full_url)

        return Listing(
            uid=uid,
            source_id=self.source.id,
            source_name=self.source.name,
            external_id=ext_id,
            title=title,
            url=full_url,
            deal_type=deal,
            property_type=prop_type,
            price=price,
            price_text=price_text,
            neighborhood=neighborhood,
            city=city or "Maringá",
            bedrooms=bedrooms,
            suites=suites,
            bathrooms=bathrooms,
            parking=parking,
            area_m2=area_m2,
            image_url=image_url,
            description=description[:400],
        )

    @staticmethod
    def _to_int(val: Any) -> int | None:
        if val is None or val == "":
            return None
        try:
            n = int(float(val))
            return n if n >= 0 else None
        except (ValueError, TypeError):
            return None
