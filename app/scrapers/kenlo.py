from __future__ import annotations

import re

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


class KenloScraper(BaseScraper):
    """
    Scraper reutilizável para imobiliárias de Maringá na plataforma Kenlo / Ingaia
    (Imobiliária Sandri, Ingaville e qualquer outra agência Kenlo adicionada pelo usuário).
    """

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

        want_apt = not property_types or "apartamento" in property_types
        want_house = not property_types or "casa" in property_types or "sobrado" in property_types
        want_other = any(t in property_types for t in ("terreno", "comercial"))

        for deal in deal_types:
            slug = "a-venda" if deal == "venda" else "para-alugar"
            type_slugs: list[str] = []
            if want_apt:
                type_slugs.append("apartamento")
            if want_house:
                type_slugs.append("casa")
            if want_other or not type_slugs:
                type_slugs.append("")

            for tslug in type_slugs:
                path = f"{base}/imoveis/{slug}/{tslug}/maringa" if tslug else f"{base}/imoveis/{slug}/maringa"
                for page in range(1, max(1, max_pages) + 1):
                    url = path if page == 1 else f"{path}?pagina={page}"
                    try:
                        html_text = await self.fetch_html(client, url)
                    except Exception:
                        continue

                    items = self._parse_page(html_text, deal)
                    if not items:
                        break
                    for item in items:
                        if item.uid not in seen:
                            seen.add(item.uid)
                            results.append(item)

        return results

    def _parse_page(self, html_text: str, deal: DealType) -> list[Listing]:
        soup = BeautifulSoup(html_text, "lxml")
        listings: list[Listing] = []

        for a in soup.select("a.card-with-buttons"):
            href = a.get("href", "").strip()
            if not href:
                continue
            full_url = self.abs_url(href)
            raw_text = clean_whitespace(a.get_text(" | ", strip=True))
            parts = [clean_whitespace(p) for p in raw_text.split("|") if clean_whitespace(p)]
            parts = [p for p in parts if p.lower() != "exclusivo"]

            ext_id = ""
            if parts and re.match(r"^[A-Z]{2}\d+", parts[0]):
                ext_id = parts[0]
            else:
                ext_id = full_url.rstrip("/").split("/")[-1]

            prop_label = parts[1] if len(parts) > 1 and ext_id == parts[0] else (parts[0] if parts else "Imóvel")

            # Location: "Zona 07 - Maringá - PR"
            neighborhood = ""
            city = "Maringá"
            m_loc = re.search(r"(?:\|\s*)([^|]{2,60})\s*-\s*([A-Za-zÀ-ÿ\s]+)\s*-\s*PR", raw_text)
            if m_loc:
                neighborhood = clean_whitespace(m_loc.group(1))
                city = clean_whitespace(m_loc.group(2))

            m_price = re.search(r"R\$\s*[\d\.,]+", raw_text)
            price = parse_brl_price(m_price.group(0)) if m_price else None
            price_text = m_price.group(0) if m_price else "Sob consulta"

            bedrooms = extract_int_before(raw_text, r"quartos?")
            suites = extract_int_before(raw_text, r"su[íi]tes?")
            bathrooms = extract_int_before(raw_text, r"banheiros?")
            parking = extract_int_before(raw_text, r"vagas?")
            area_m2 = parse_float_area(raw_text)

            img = a.find("img")
            image_url = (img.get("src") or img.get("data-src") or "") if img else ""

            title_bits = [prop_label]
            if bedrooms:
                title_bits.append(f"{bedrooms} quartos")
            if area_m2:
                title_bits.append(f"{area_m2:.0f}m²")
            if neighborhood:
                title_bits.append(f"em {neighborhood}")
            title = " ".join(title_bits)

            prop_type = classify_property_type(f"{prop_label} {href}")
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
                    city=city,
                    bedrooms=bedrooms,
                    suites=suites,
                    bathrooms=bathrooms,
                    parking=parking,
                    area_m2=area_m2,
                    image_url=image_url,
                )
            )
        return listings
