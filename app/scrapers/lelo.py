from __future__ import annotations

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


class LeloScraper(BaseScraper):
    """Scraper para Lélo Imóveis (Maringá-PR)."""

    async def scrape(
        self,
        client: httpx.AsyncClient,
        deal_types: list[DealType],
        property_types: list[str],
        max_pages: int = 2,
    ) -> list[Listing]:
        base = self.source.base_url.rstrip("/")
        results: list[Listing] = []
        seen: set[str] = set()

        for deal in deal_types:
            slug = "venda" if deal == "venda" else "locacao"
            for page in range(1, max(1, max_pages) + 1):
                url = f"{base}/imoveis/{slug}" if page == 1 else f"{base}/imoveis/{slug}/pagina-{page}"
                try:
                    html_text = await self.fetch_html(client, url)
                except Exception:
                    continue

                page_items = self._parse_page(html_text, deal)
                if not page_items:
                    break
                for item in page_items:
                    if item.uid not in seen:
                        seen.add(item.uid)
                        results.append(item)

        return results

    def _parse_page(self, html_text: str, deal: DealType) -> list[Listing]:
        soup = BeautifulSoup(html_text, "lxml")
        listings: list[Listing] = []

        for a in soup.select("a.properties__link"):
            href = a.get("href", "").strip()
            if not href:
                continue
            full_url = self.abs_url(href)
            raw_text = clean_whitespace(a.get_text(" | ", strip=True))
            img = a.find("img")
            img_alt = clean_whitespace(img.get("alt", "")) if img else ""
            image_url = (img.get("src") or img.get("data-src") or "") if img else ""

            parts = [clean_whitespace(p) for p in raw_text.split("|") if clean_whitespace(p)]
            ext_id = ""
            if parts and re.match(r"^\d{3,}\.\d+", parts[0]):
                ext_id = parts[0]
            else:
                m_id = re.search(r"/(\d+\.\d+)$", href)
                if m_id:
                    ext_id = m_id.group(1)

            # Price from text or img alt or URL slug
            m_price = re.search(r"R\$\s*\|?\s*([\d\.,]+)", raw_text) or re.search(r"R\$\s*([\d\.,]+)", img_alt)
            price = parse_brl_price(m_price.group(1)) if m_price else None
            if price is None:
                m_slug_price = re.search(r"-rs-(\d+)", href)
                if m_slug_price:
                    price = parse_brl_price(m_slug_price.group(1))
            price_text = f"R$ {price:,.0f}".replace(",", ".") if price else "Sob consulta"

            # Neighborhood & City: "Parque das Bandeiras - Maringa/PR"
            neighborhood = ""
            city = "Maringá"
            m_loc = re.search(r"(?:\|\s*)([^|]{2,60})\s*-\s*([A-Za-zÀ-ÿ\s]+)/PR", raw_text)
            if m_loc:
                neighborhood = clean_whitespace(m_loc.group(1))
                city = clean_whitespace(m_loc.group(2))

            # Address (e.g. "R. Francisco Glicerio, 1345,")
            address = ""
            for p in parts[1:5]:
                if re.match(r"^(R\.|Rua|Av\.|Avenida|Al\.|Travessa|Praça)", p, re.I):
                    address = p.rstrip(",")
                    break

            # Bedrooms / Parking from URL slug (reliable on Lélo: "-3-quartos-...-2-vagas-")
            m_bed = re.search(r"-(\d+)-quartos?", href)
            bedrooms = int(m_bed.group(1)) if m_bed else None
            m_park = re.search(r"-(\d+)-vagas?", href)
            parking = int(m_park.group(1)) if m_park else (1 if "com-garagem" in href else None)

            area_m2 = parse_float_area(raw_text) or parse_float_area(img_alt)
            prop_label = parts[1] if len(parts) > 1 and ext_id else (parts[0] if parts else "Imóvel")
            title = img_alt or f"{prop_label} em {neighborhood or city}"
            prop_type = classify_property_type(f"{prop_label} {title} {href}")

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
                    city="Maringá" if "maring" in city.lower() else city,
                    address=address,
                    bedrooms=bedrooms,
                    parking=parking,
                    area_m2=area_m2,
                    image_url=image_url,
                )
            )

        return listings
