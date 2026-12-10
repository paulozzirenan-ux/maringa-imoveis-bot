from __future__ import annotations

from typing import Optional

from app.models import FilterConfig, SourceConfig
from app.scrapers.base import BaseScraper
from app.scrapers.chavesnamao import ChavesNaMaoScraper
from app.scrapers.cidadeverde import CidadeVerdeScraper
from app.scrapers.generic import GenericRealEstateScraper
from app.scrapers.kenlo import KenloScraper
from app.scrapers.lelo import LeloScraper
from app.scrapers.praedium import PraediumScraper
from app.scrapers.silvioiwata import SilvioIwataScraper
from app.scrapers.sub100_site import Sub100SiteScraper

SCRAPER_MAP: dict[str, type[BaseScraper]] = {
    "chavesnamao": ChavesNaMaoScraper,
    "silvioiwata": SilvioIwataScraper,
    "lelo": LeloScraper,
    "cidadeverde": CidadeVerdeScraper,
    "sub100_site": Sub100SiteScraper,
    "kenlo": KenloScraper,
    "praedium": PraediumScraper,
    "generic": GenericRealEstateScraper,
}


def build_scraper(source: SourceConfig, filters: Optional[FilterConfig] = None) -> BaseScraper:
    cls = SCRAPER_MAP.get(source.scraper_type, GenericRealEstateScraper)
    return cls(source, filters=filters)
