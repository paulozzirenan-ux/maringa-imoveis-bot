from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from typing import Optional
from urllib.parse import urljoin

import httpx

from app.filters import normalize_text
from app.models import DealType, FilterConfig, Listing, PropertyType, SourceConfig

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
}


def make_uid(source_id: str, identifier: str) -> str:
    clean = identifier.strip().lower()
    digest = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:16]
    return f"{source_id}:{digest}"


def parse_brl_price(text: str | int | float | None) -> Optional[float]:
    if text is None:
        return None
    if isinstance(text, (int, float)):
        val = float(text)
        return val if val > 0 else None
    s = str(text).strip()
    if not s:
        return None
    if "consulta" in s.lower():
        return None
    m = re.search(r"(\d[\d\.\,]*)", s)
    if not m:
        return None
    num = m.group(1)
    # Handle formats like "450.000,00", "450.000", "450000.00", "450000"
    if "," in num and "." in num:
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "," in num:
        parts = num.split(",")
        if len(parts[-1]) == 2:
            num = num.replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "." in num:
        parts = num.split(".")
        # "450.000" -> thousands separator; "450000.00" -> decimal
        if len(parts[-1]) == 3:
            num = num.replace(".", "")
    try:
        val = float(num)
        return val if val >= 100 else None
    except ValueError:
        return None


def parse_float_area(text: str | int | float | None) -> Optional[float]:
    if text is None:
        return None
    if isinstance(text, (int, float)):
        val = float(text)
        return val if 5 <= val <= 100000 else None
    m = re.search(r"(\d+(?:[\.,]\d+)?)\s*m(?:²|2)?", str(text), re.I)
    if not m:
        return None
    try:
        val = float(m.group(1).replace(".", "").replace(",", ".")) if m.group(1).count(".") > 1 else float(m.group(1).replace(",", "."))
        return val if 5 <= val <= 100000 else None
    except ValueError:
        return None


def parse_usable_area(text: str | None) -> Optional[float]:
    """
    Extrai SOMENTE área útil / privativa / construída de um texto,
    ignorando explicitamente metragens marcadas como área total ou terreno.
    """
    if not text:
        return None
    s = str(text)
    patterns = (
        # Ex: "50,55 | m² útil", "44 m² | Privativos", "65 m² privativa", "80 m² construída"
        r"(\d+(?:[\.,]\d+)?)\s*(?:\|\s*)?m(?:²|2)\s*(?:\|\s*)?(?:privativ\w*|[úu]til|[úu]teis|constru[íi]d\w*)",
        # Ex: "65 m² de área útil", "65m² área privativa"
        r"(\d+(?:[\.,]\d+)?)\s*m(?:²|2)\s*(?:de\s+)?[áa]rea\s*(?:privativ\w*|[úu]til|constru[íi]d\w*)",
        # Ex: "Área útil: 65 m²", "Área privativa | 65,5 m²"
        r"[áa]rea\s*(?:privativ\w*|[úu]til|constru[íi]d\w*)\s*(?:de\s*)?[:\-|]?\s*(\d+(?:[\.,]\d+)?)\s*m(?:²|2)",
    )
    for pat in patterns:
        m = re.search(pat, s, re.I)
        if m:
            return parse_float_area(f"{m.group(1)} m²")
    return None


def extract_int_before(text: str, pattern: str) -> Optional[int]:
    m = re.search(rf"(\d+)\s*(?:\|\s*)?(?:{pattern})", text, re.I)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def classify_property_type(text: str) -> PropertyType:
    t = normalize_text(text)
    if any(k in t for k in ("apartamento", "apto", "cobertura", "kitnet", "studio", "flat", "loft", "duplex")):
        return "apartamento"
    if "sobrado" in t:
        return "sobrado"
    if any(k in t for k in ("casa", "residencia", "chacara", "condominio horizontal", "geminada")):
        return "casa"
    if any(k in t for k in ("terreno", "lote", "area rural", "sitio", "fazenda")):
        return "terreno"
    if any(k in t for k in ("comercial", "sala", "loja", "barracao", "galpao", "ponto", "predio", "escritorio")):
        return "comercial"
    return "outro"


def clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()


class BaseScraper(ABC):
    def __init__(self, source: SourceConfig, filters: Optional[FilterConfig] = None):
        self.source = source
        self.filters = filters

    async def fetch_html(self, client: httpx.AsyncClient, url: str) -> str:
        resp = await client.get(url, headers=DEFAULT_HEADERS, follow_redirects=True)
        resp.raise_for_status()
        return resp.text

    def abs_url(self, href: str) -> str:
        return urljoin(self.source.base_url.rstrip("/") + "/", href)

    @abstractmethod
    async def scrape(
        self,
        client: httpx.AsyncClient,
        deal_types: list[DealType],
        property_types: list[str],
        max_pages: int = 2,
    ) -> list[Listing]:
        ...
