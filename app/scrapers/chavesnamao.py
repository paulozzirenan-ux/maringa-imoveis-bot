from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.models import DealType, Listing
from app.scrapers.base import (
    BaseScraper,
    classify_property_type,
    clean_whitespace,
    make_uid,
    parse_brl_price,
    parse_float_area,
)


class ChavesNaMaoScraper(BaseScraper):
    """
    Scraper para o portal Chaves na Mão (Maringá-PR).
    Extrai os imóveis diretamente do JSON-LD RealEstateListing (30 imóveis por página).
    """

    def _build_urls(self, deal_types: list[DealType], property_types: list[str], max_pages: int) -> list[tuple[str, DealType]]:
        paths: list[tuple[str, DealType]] = []
        want_apt = not property_types or "apartamento" in property_types
        want_house = not property_types or "casa" in property_types or "sobrado" in property_types
        want_other = any(t in property_types for t in ("terreno", "comercial"))

        for deal in deal_types:
            suffix = "a-venda" if deal == "venda" else "para-alugar"
            if want_apt:
                paths.append((f"https://www.chavesnamao.com.br/apartamentos-{suffix}/pr-maringa/", deal))
            if want_house:
                paths.append((f"https://www.chavesnamao.com.br/casas-{suffix}/pr-maringa/", deal))
            if want_other or (not want_apt and not want_house):
                paths.append((f"https://www.chavesnamao.com.br/imoveis-{suffix}/pr-maringa/", deal))

        filtro_parts: list[str] = []
        f = self.filters
        if f is not None:
            if f.min_price is not None and f.min_price > 0:
                filtro_parts.append(f"pmin:{int(f.min_price)}")
            if f.max_price is not None and f.max_price > 0:
                filtro_parts.append(f"pmax:{int(f.max_price)}")
            if f.min_area_m2 is not None and f.min_area_m2 > 0:
                filtro_parts.append(f"amin:{int(f.min_area_m2)}")
            if f.max_area_m2 is not None and f.max_area_m2 > 0:
                filtro_parts.append(f"amax:{int(f.max_area_m2)}")
        filtro_qs = f"filtro={','.join(filtro_parts)}" if filtro_parts else ""

        urls: list[tuple[str, DealType]] = []
        for base_url, deal in paths:
            for page in range(1, max(1, max_pages) + 1):
                params: list[str] = []
                if filtro_qs:
                    params.append(filtro_qs)
                if page > 1:
                    params.append(f"pg={page}")
                url = f"{base_url}?{'&'.join(params)}" if params else base_url
                urls.append((url, deal))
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
        listings: list[Listing] = []
        blocks = re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text,
            re.S | re.I,
        )

        # Collect images from Product JSON-LD as fallback order if needed
        product_images: list[str] = []
        real_estate_offers: list[dict[str, Any]] = []

        for raw in blocks:
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            t = obj.get("@type")
            if t == "Product" and isinstance(obj.get("image"), list):
                product_images = [img for img in obj["image"] if isinstance(img, str)]
            elif t == "RealEstateListing":
                offers = obj.get("offers", {})
                if isinstance(offers, dict) and isinstance(offers.get("itemListElement"), list):
                    real_estate_offers = offers["itemListElement"]

        for idx, offer in enumerate(real_estate_offers):
            if not isinstance(offer, dict):
                continue
            item_offered = offer.get("itemOffered") or {}
            prop_url = clean_whitespace(offer.get("url") or item_offered.get("@id") or "")
            if not prop_url:
                continue

            title = clean_whitespace(offer.get("name") or item_offered.get("name") or "Imóvel em Maringá")
            price = parse_brl_price(offer.get("price"))
            price_text = f"R$ {price:,.0f}".replace(",", ".") if price else "Sob consulta"

            # Extract ID from URL like .../id-47606980/
            m_id = re.search(r"id-(\d+)", prop_url)
            ext_id = m_id.group(1) if m_id else ""

            # Bedrooms / Bathrooms / Area
            bedrooms = self._extract_quant_int(item_offered.get("numberOfBedrooms") or item_offered.get("numberOfRooms"))
            bathrooms = self._extract_quant_int(item_offered.get("numberOfBathroomsTotal"))
            floor_size = item_offered.get("floorSize")
            area_m2 = None
            if isinstance(floor_size, dict):
                area_m2 = parse_float_area(floor_size.get("unitText") or floor_size.get("value"))
            elif floor_size:
                area_m2 = parse_float_area(floor_size)

            addr = item_offered.get("address") or {}
            neighborhood = clean_whitespace(addr.get("addressLocality") or "")
            street = clean_whitespace(addr.get("streetAddress") or "")
            city = "Maringá"

            schema_type = str(item_offered.get("@type") or "")
            prop_type = classify_property_type(f"{schema_type} {title} {prop_url}")
            if schema_type.lower() == "apartment":
                prop_type = "apartamento"
            elif schema_type.lower() == "house" and prop_type == "outro":
                prop_type = "casa"

            image_url = ""
            if isinstance(item_offered.get("image"), str):
                image_url = item_offered["image"]
            elif isinstance(offer.get("image"), str):
                image_url = offer["image"]
            elif idx < len(product_images):
                image_url = product_images[idx]

            uid = make_uid(self.source.id, ext_id or prop_url)
            listings.append(
                Listing(
                    uid=uid,
                    source_id=self.source.id,
                    source_name=self.source.name,
                    external_id=ext_id,
                    title=title,
                    url=prop_url,
                    deal_type=deal,
                    property_type=prop_type,
                    price=price,
                    price_text=price_text,
                    neighborhood=neighborhood,
                    city=city,
                    address=street,
                    bedrooms=bedrooms,
                    bathrooms=bathrooms,
                    area_m2=area_m2,
                    image_url=image_url,
                )
            )
        return listings

    @staticmethod
    def _extract_quant_int(val: Any) -> int | None:
        if val is None:
            return None
        if isinstance(val, int):
            return val
        if isinstance(val, str) and val.isdigit():
            return int(val)
        if isinstance(val, dict):
            for k in ("value", "minValue", "maxValue"):
                v = val.get(k)
                if isinstance(v, (int, float)):
                    return int(v)
        return None
