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
    parse_usable_area,
)


class CidadeVerdeScraper(BaseScraper):
    """Scraper para Imobiliária Cidade Verde (Maringá-PR) via Next.js __NEXT_DATA__."""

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
                url = (
                    f"{base}/buscar/maringa-pr-brasil/{slug}"
                    if page == 1
                    else f"{base}/buscar/maringa-pr-brasil/{slug}?pagina={page}"
                )
                try:
                    html_text = await self.fetch_html(client, url)
                except Exception:
                    continue

                items, total_available = self._parse_next_data(html_text, deal)
                if not items:
                    break
                new_in_page = 0
                for item in items:
                    if item.uid not in seen:
                        seen.add(item.uid)
                        results.append(item)
                        new_in_page += 1
                if new_in_page == 0 or (total_available is not None and len(results) >= total_available):
                    break

        return results

    def _parse_next_data(self, html_text: str, deal: DealType) -> tuple[list[Listing], int | None]:
        m = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html_text, re.S)
        if not m:
            return [], None
        try:
            data = json.loads(m.group(1))
        except Exception:
            return [], None

        buscar_data = (
            data.get("props", {})
            .get("pageProps", {})
            .get("initialBuscarData", {})
        )
        if not isinstance(buscar_data, dict):
            return [], None
        total_raw = buscar_data.get("imoveisTotal")
        total_available = int(total_raw) if isinstance(total_raw, (int, float)) else None
        imoveis = buscar_data.get("imoveis", [])
        if not isinstance(imoveis, list):
            return [], total_available

        # Also map URLs from ItemList JSON-LD if available
        code_to_url: dict[str, str] = {}
        for href in re.findall(r'href=["\'](/imoveis/[^"\']+)["\']', html_text):
            m_code = re.search(r"-([A-Z]{2}\d+)(?:\?|$)", href)
            if m_code:
                code_to_url[m_code.group(1)] = self.abs_url(href)

        listings: list[Listing] = []
        for raw in imoveis:
            if not isinstance(raw, dict):
                continue
            code = str(raw.get("codigo") or "").strip()
            title = clean_whitespace(raw.get("titulo") or f"{raw.get('tipoImovel', 'Imóvel')} em Maringá")

            slug_url = raw.get("url") or raw.get("slug") or ""
            if slug_url:
                prop_url = slug_url if slug_url.startswith("http") else self.abs_url(f"/imoveis/{slug_url.lstrip('/')}")
            elif code and code in code_to_url:
                prop_url = code_to_url[code]
            else:
                prop_url = self.abs_url(f"/imoveis/{code}") if code else self.source.base_url

            price_raw = raw.get("precoVenda") if deal == "venda" else (raw.get("precoLocacao") or raw.get("preco"))
            if price_raw is None:
                price_raw = raw.get("preco") or raw.get("precoVenda")
            price = parse_brl_price(price_raw)
            price_text = f"R$ {price:,.0f}".replace(",", ".") if price else "Sob consulta"

            neighborhood = clean_whitespace(str(raw.get("bairro") or ""))
            city = clean_whitespace(str(raw.get("cidade") or "Maringá"))
            street = clean_whitespace(str(raw.get("endereco") or ""))
            numero = clean_whitespace(str(raw.get("numero") or ""))
            address = f"{street}, {numero}".strip(", ") if street else ""

            bedrooms = self._to_int(raw.get("dormitorios") or raw.get("quartos"))
            suites = self._to_int(raw.get("suites"))
            bathrooms = self._to_int(raw.get("banheiros"))
            parking = self._to_int(raw.get("vagas") or raw.get("garagens"))
            # Nunca usar areaTotal como fallback; priorizar areaUtil/areaPrivativa ou área útil no título
            area_m2 = parse_float_area(raw.get("areaUtil") or raw.get("areaPrivativa"))
            if area_m2 is None:
                area_m2 = parse_usable_area(title)
            if area_m2 is None and title and not re.search(r"\b(?:total|terreno)\b", title, re.I):
                area_m2 = parse_float_area(title)

            image_url = str(raw.get("image") or raw.get("thumbnail") or "")
            tipo_raw = str(raw.get("tipoImovel") or "")
            prop_type = classify_property_type(f"{tipo_raw} {title}")

            uid = make_uid(self.source.id, code or prop_url)
            listings.append(
                Listing(
                    uid=uid,
                    source_id=self.source.id,
                    source_name=self.source.name,
                    external_id=code,
                    title=title,
                    url=prop_url,
                    deal_type=deal,
                    property_type=prop_type,
                    price=price,
                    price_text=price_text,
                    neighborhood=neighborhood,
                    city=city,
                    address=address,
                    bedrooms=bedrooms,
                    suites=suites,
                    bathrooms=bathrooms,
                    parking=parking,
                    area_m2=area_m2,
                    image_url=image_url,
                )
            )
        return listings, total_available

    @staticmethod
    def _to_int(val: Any) -> int | None:
        if val is None or val == "":
            return None
        try:
            n = int(float(val))
            return n if n >= 0 else None
        except (ValueError, TypeError):
            return None
