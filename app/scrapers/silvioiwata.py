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
    parse_usable_area,
)


class SilvioIwataScraper(BaseScraper):
    """Scraper para Imobiliária Silvio Iwata (Maringá-PR)."""

    def _build_urls(self, deal_types: list[DealType], property_types: list[str], max_pages: int) -> list[tuple[str, DealType]]:
        base = self.source.base_url.rstrip("/")
        paths: list[tuple[str, DealType]] = []
        want_apt = not property_types or "apartamento" in property_types
        want_house = not property_types or "casa" in property_types or "sobrado" in property_types

        for deal in deal_types:
            action = "venda" if deal == "venda" else "alugar"
            if want_apt:
                paths.append((f"{base}/{action}/apartamento/pr/maringa", deal))
            if want_house:
                paths.append((f"{base}/{action}/casa/pr/maringa", deal))
                paths.append((f"{base}/{action}/casa-em-condominio/pr/maringa", deal))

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
        soup = BeautifulSoup(html_text, "lxml")
        listings: list[Listing] = []
        seen_hrefs: set[str] = set()

        for a in soup.select('a[href*="/imovel/"]'):
            href = a.get("href", "").strip()
            if not href or href in seen_hrefs:
                continue
            seen_hrefs.add(href)

            # Climb up to card container that holds price & details
            card = a
            for _ in range(5):
                if card.parent and ("R$" in card.get_text(" ", strip=True) or "Ver Detalhes" in card.get_text(" ", strip=True)):
                    if len(card.get_text(" ", strip=True)) >= 40:
                        break
                if card.parent:
                    card = card.parent

            raw_text = clean_whitespace(card.get_text(" | ", strip=True))
            if len(raw_text) < 20:
                continue

            full_url = self.abs_url(href)

            # Code: "Cód. | 00004629" or "cod-00004629"
            m_code = re.search(r"C[óo]d\.?\s*\|?\s*([A-Z0-9-]+)", raw_text, re.I) or re.search(r"cod-([a-z0-9]+)", href, re.I)
            ext_id = m_code.group(1) if m_code else ""

            # Price
            m_price = re.search(r"R\$\s*[\d\.,]+", raw_text)
            price = parse_brl_price(m_price.group(0)) if m_price else None
            price_text = m_price.group(0) if m_price else "Sob consulta"

            # Neighborhood: "Vila Bosque, Maringá/PR"
            neighborhood = ""
            m_neigh = re.search(r"(?:\|\s*)([^|]{3,60}),\s*Maring[áa]/PR", raw_text, re.I)
            if m_neigh:
                neighborhood = clean_whitespace(m_neigh.group(1))

            # Title: segment containing Apartamento/Casa/Sobrado/Terreno (skip location line ", Maringá/PR")
            title = ""
            for part in raw_text.split("|"):
                p = clean_whitespace(part)
                if "maringá/pr" in p.lower() or "maringa/pr" in p.lower():
                    continue
                if len(p) > 15 and any(w in p.lower() for w in ("apartamento", "casa", "sobrado", "cobertura", "terreno", "kitnet", "imóvel")):
                    title = p
                    break
            if not title:
                title = clean_whitespace(href.split("/")[-1].replace("-", " ").title())

            bedrooms = extract_int_before(raw_text, r"quartos?")
            suites = extract_int_before(raw_text, r"su[íi]tes?")
            bathrooms = extract_int_before(raw_text, r"banheiros?")
            parking = extract_int_before(raw_text, r"vagas?")
            # Na Silvio Iwata, usar apenas área marcada como Privativos/Útil/Construída (ignorar Total)
            area_m2 = parse_usable_area(raw_text)

            img = card.find("img")
            image_url = ""
            if img:
                image_url = img.get("src") or img.get("data-src") or ""
                if image_url.startswith("/"):
                    image_url = self.abs_url(image_url)

            prop_type = classify_property_type(f"{title} {href}")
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
                    bedrooms=bedrooms,
                    suites=suites,
                    bathrooms=bathrooms,
                    parking=parking,
                    area_m2=area_m2,
                    image_url=image_url,
                )
            )

        return listings
