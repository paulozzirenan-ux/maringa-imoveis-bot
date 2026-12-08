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
)


class GenericRealEstateScraper(BaseScraper):
    """
    Scraper genérico inteligente para sites personalizados de imobiliárias de Maringá
    adicionados pelo usuário no painel web.
    1. Tenta extrair via JSON-LD (ItemList / RealEstateListing / Offer / Product).
    2. Caso não haja JSON-LD, usa heurística de cards HTML contendo link + preço R$.
    """

    async def scrape(
        self,
        client: httpx.AsyncClient,
        deal_types: list[DealType],
        property_types: list[str],
        max_pages: int = 1,
    ) -> list[Listing]:
        default_deal: DealType = "aluguel" if ("alug" in self.source.base_url.lower() or "loca" in self.source.base_url.lower()) else "venda"
        if default_deal not in deal_types and deal_types:
            # Still scrape if it's a homepage, otherwise skip mismatched deal
            if any(k in self.source.base_url.lower() for k in ("venda", "alug", "loca", "comprar")):
                return []

        try:
            html_text = await self.fetch_html(client, self.source.base_url)
        except Exception:
            return []

        items = self._extract_from_jsonld(html_text, default_deal)
        if not items:
            items = self._extract_from_cards(html_text, default_deal)
        return items

    def _extract_from_jsonld(self, html_text: str, deal: DealType) -> list[Listing]:
        listings: list[Listing] = []
        seen: set[str] = set()

        for raw in re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text,
            re.S | re.I,
        ):
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            for node in self._flatten_items(obj):
                url = clean_whitespace(str(node.get("url") or node.get("@id") or ""))
                name = clean_whitespace(str(node.get("name") or ""))
                if not url or not name or not url.startswith("http"):
                    continue
                offers = node.get("offers") if isinstance(node.get("offers"), dict) else {}
                price = parse_brl_price(node.get("price") or offers.get("price"))
                img = node.get("image")
                image_url = img[0] if isinstance(img, list) and img else (img if isinstance(img, str) else "")

                uid = make_uid(self.source.id, url)
                if uid in seen:
                    continue
                seen.add(uid)

                listings.append(
                    Listing(
                        uid=uid,
                        source_id=self.source.id,
                        source_name=self.source.name,
                        title=name,
                        url=url,
                        deal_type=deal,
                        property_type=classify_property_type(f"{name} {url}"),
                        price=price,
                        price_text=f"R$ {price:,.0f}".replace(",", ".") if price else "Sob consulta",
                        city="Maringá",
                        image_url=image_url,
                    )
                )
        return listings

    def _flatten_items(self, obj: Any) -> list[dict]:
        found: list[dict] = []
        if isinstance(obj, list):
            for x in obj:
                found.extend(self._flatten_items(x))
        elif isinstance(obj, dict):
            t = str(obj.get("@type") or "")
            if t in ("RealEstateListing", "Apartment", "House", "SingleFamilyResidence", "Offer"):
                found.append(obj)
            if "itemListElement" in obj and isinstance(obj["itemListElement"], list):
                for el in obj["itemListElement"]:
                    if isinstance(el, dict):
                        found.append(el.get("item") if isinstance(el.get("item"), dict) else el)
            if "@graph" in obj:
                found.extend(self._flatten_items(obj["@graph"]))
            if "mainEntity" in obj:
                found.extend(self._flatten_items(obj["mainEntity"]))
        return found

    def _extract_from_cards(self, html_text: str, deal: DealType) -> list[Listing]:
        soup = BeautifulSoup(html_text, "lxml")
        listings: list[Listing] = []
        seen: set[str] = set()

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not any(k in href.lower() for k in ("/imovel", "/imoveis/", "/apartamento", "/casa", "/sobrado", "/detalhe")):
                continue
            full_url = self.abs_url(href)
            if full_url in seen or full_url.rstrip("/") == self.source.base_url.rstrip("/"):
                continue

            card = a
            for _ in range(3):
                if "R$" in card.get_text(" ", strip=True):
                    break
                if card.parent:
                    card = card.parent

            txt = clean_whitespace(card.get_text(" | ", strip=True))
            m_price = re.search(r"R\$\s*[\d\.,]+", txt)
            if not m_price or len(txt) > 1200:
                continue

            seen.add(full_url)
            price = parse_brl_price(m_price.group(0))
            img = card.find("img")
            image_url = (img.get("src") or img.get("data-src") or "") if img else ""
            if image_url.startswith("/"):
                image_url = self.abs_url(image_url)

            title = clean_whitespace(a.get("title") or (img.get("alt") if img else "") or txt[:110])
            listings.append(
                Listing(
                    uid=make_uid(self.source.id, full_url),
                    source_id=self.source.id,
                    source_name=self.source.name,
                    title=title,
                    url=full_url,
                    deal_type=deal,
                    property_type=classify_property_type(f"{title} {full_url}"),
                    price=price,
                    price_text=m_price.group(0),
                    city="Maringá",
                    bedrooms=extract_int_before(txt, r"quartos?|dorm"),
                    parking=extract_int_before(txt, r"vagas?"),
                    area_m2=parse_float_area(txt),
                    image_url=image_url,
                )
            )
            if len(listings) >= 40:
                break
        return listings
