from __future__ import annotations

import json
import re

import httpx
from bs4 import BeautifulSoup

from app.models import DealType, Listing
from app.scrapers.base import (
    BaseScraper,
    classify_property_type,
    clean_whitespace,
    make_uid,
    parse_brl_price,
    parse_float_area,
)


class Sub100SiteScraper(BaseScraper):
    """
    Scraper reutilizável para todas as imobiliárias de Maringá na plataforma Sub100
    (Massaru, Paiaguás, Ideal Maringá e qualquer outra agência Sub100 adicionada pelo usuário).
    """

    def _build_urls(self, deal_types: list[DealType], property_types: list[str], max_pages: int) -> list[tuple[str, DealType]]:
        base = self.source.base_url.rstrip("/")
        paths: list[tuple[str, DealType]] = []
        want_apt = not property_types or "apartamento" in property_types
        want_house = not property_types or "casa" in property_types or "sobrado" in property_types
        want_other = any(t in property_types for t in ("terreno", "comercial"))

        for deal in deal_types:
            slug = "venda" if deal == "venda" else "locacao"
            if want_apt:
                paths.append((f"{base}/imoveis/{slug}/apartamentos/10-maringa-pr", deal))
            if want_house:
                paths.append((f"{base}/imoveis/{slug}/casas-ou-sobrados/10-maringa-pr", deal))
            if want_other:
                paths.append((f"{base}/imoveis/{slug}/terrenos/10-maringa-pr", deal))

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

            for item in self._parse_page(html_text, deal):
                if item.uid not in seen:
                    seen.add(item.uid)
                    results.append(item)

        return results

    def _parse_page(self, html_text: str, deal: DealType) -> list[Listing]:
        # Step 1: Parse JSON-LD ItemList (guaranteed price, name, url, image)
        ld_map: dict[str, dict] = {}
        for raw in re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text,
            re.S | re.I,
        ):
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            graph = obj.get("@graph", []) if isinstance(obj, dict) else []
            for node in graph:
                if isinstance(node, dict) and node.get("@type") == "CollectionPage":
                    items = node.get("mainEntity", {}).get("itemListElement", [])
                    for entry in items:
                        it = entry.get("item", {}) if isinstance(entry, dict) else {}
                        u = clean_whitespace(it.get("url") or "")
                        if u:
                            ld_map[u] = it

        # Step 2: Enrich from HTML cards (<a href="/imovel/...">)
        soup = BeautifulSoup(html_text, "lxml")
        listings: list[Listing] = []
        seen_urls: set[str] = set()

        for a in soup.select('a[href*="/imovel/"]'):
            href = a.get("href", "").strip()
            if not href:
                continue
            full_url = self.abs_url(href)
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            raw_text = clean_whitespace(a.get_text(" | ", strip=True))
            if "Valor" not in raw_text and "R$" not in raw_text and full_url not in ld_map:
                continue

            ld = ld_map.get(full_url, {})
            m_code = re.search(r"/imovel/(\d+)/", full_url)
            ext_id = m_code.group(1) if m_code else ""

            # Price
            price = parse_brl_price((ld.get("offers") or {}).get("price"))
            if price is None:
                m_price = re.search(r"R\$\s*[\d\.,]+", raw_text)
                price = parse_brl_price(m_price.group(0)) if m_price else None
            price_text = f"R$ {price:,.0f}".replace(",", ".") if price else "Sob consulta"

            # Neighborhood from card text ("Zona 07, Maringá - PR") or URL slug
            neighborhood = ""
            m_neigh = re.search(r"(?:\|\s*)([^|]{2,60}),\s*Maring[áa]\s*-\s*PR", raw_text, re.I)
            if m_neigh:
                neighborhood = clean_whitespace(m_neigh.group(1))
            else:
                slug_part = full_url.rstrip("/").split("/")[-1]
                neighborhood = slug_part.replace("-", " ").title()

            # Address ("Endereço | Rua Arthur Thomas, 830")
            address = ""
            m_addr = re.search(r"Endere[çc]o\s*\|\s*([^|]+)", raw_text, re.I)
            if m_addr:
                address = clean_whitespace(m_addr.group(1))

            # Title
            title = clean_whitespace(ld.get("name") or "")
            if not title:
                m_ed = re.search(r"Edif[íi]cio\s*\|\s*([^|]+)", raw_text, re.I)
                ed = clean_whitespace(m_ed.group(1)) if m_ed else ""
                prop_word = "Apartamento" if "apartamento" in full_url else ("Casa/Sobrado" if "casa" in full_url or "sobrado" in full_url else "Imóvel")
                title = f"{prop_word} {ed} — {neighborhood}".strip(" —")

            # Na plataforma Sub100, distinguir área privativa/útil/construída de área total pelo ícone do card
            area_m2 = None
            usable_icon = a.select_one(".icon-area_privativa, .icon-area_util, .icon-area_construida")
            if usable_icon and usable_icon.parent:
                area_m2 = parse_float_area(usable_icon.parent.get_text(" ", strip=True))
            elif not a.select_one(".icon-area_total"):
                area_m2 = parse_float_area(raw_text)

            # Parse Sub100 bedrooms/suites pattern right after "Maringá - PR | ..."
            bedrooms = None
            suites = None
            parking = None
            m_after_city = re.search(r"Maring[áa]\s*-\s*PR\s*\|(.*?)(?:Valor|R\$|$)", raw_text, re.I)
            if m_after_city:
                specs_seg = [clean_whitespace(s) for s in m_after_city.group(1).split("|") if clean_whitespace(s)]
                # Sub100 format: e.g. ["1 + 2", "2", "1", "77,02 m²"] where "1 + 2" means 1 suite + 2 dorms = 3 quartos
                if specs_seg:
                    first = specs_seg[0]
                    m_plus = re.match(r"^(\d+)\s*\+\s*(\d+)$", first)
                    if m_plus:
                        suites = int(m_plus.group(1))
                        bedrooms = int(m_plus.group(1)) + int(m_plus.group(2))
                    elif first.isdigit():
                        bedrooms = int(first)
                if len(specs_seg) >= 3 and specs_seg[2].isdigit():
                    parking = int(specs_seg[2])

            image_url = str(ld.get("image") or "")
            if not image_url:
                img = a.find("img")
                if img:
                    image_url = img.get("src") or img.get("data-src") or ""

            prop_type = classify_property_type(f"{title} {full_url}")
            uid = make_uid(self.source.id, ext_id or full_url)
            listings.append(
                Listing(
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
                    city="Maringá",
                    address=address,
                    bedrooms=bedrooms,
                    suites=suites,
                    parking=parking,
                    area_m2=area_m2,
                    image_url=image_url,
                )
            )

        # Fallback: include any JSON-LD items that weren't matched in <a> tags
        for full_url, ld in ld_map.items():
            if full_url in seen_urls:
                continue
            price = parse_brl_price((ld.get("offers") or {}).get("price"))
            title = clean_whitespace(ld.get("name") or "Imóvel em Maringá")
            slug_part = full_url.rstrip("/").split("/")[-1]
            m_code = re.search(r"/imovel/(\d+)/", full_url)
            ext_id = m_code.group(1) if m_code else ""
            listings.append(
                Listing(
                    uid=make_uid(self.source.id, ext_id or full_url),
                    source_id=self.source.id,
                    source_name=self.source.name,
                    external_id=ext_id,
                    title=title,
                    url=full_url,
                    deal_type=deal,
                    property_type=classify_property_type(f"{title} {full_url}"),
                    price=price,
                    price_text=f"R$ {price:,.0f}".replace(",", ".") if price else "Sob consulta",
                    neighborhood=slug_part.replace("-", " ").title(),
                    city="Maringá",
                    image_url=str(ld.get("image") or ""),
                )
            )

        return listings
