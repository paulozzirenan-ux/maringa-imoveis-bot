from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


DealType = Literal["venda", "aluguel"]
PropertyType = Literal["apartamento", "casa", "sobrado", "terreno", "comercial", "outro"]


class Listing(BaseModel):
    uid: str  # Stable hash/key: source_id:external_id_or_url
    source_id: str
    source_name: str
    external_id: str = ""
    title: str
    url: str
    deal_type: DealType = "venda"
    property_type: PropertyType = "outro"
    price: Optional[float] = None  # None when "Sob consulta"
    price_text: str = ""
    neighborhood: str = ""
    city: str = "Maringá"
    address: str = ""
    bedrooms: Optional[int] = None
    suites: Optional[int] = None
    bathrooms: Optional[int] = None
    parking: Optional[int] = None
    area_m2: Optional[float] = None
    image_url: str = ""
    description: str = ""
    first_seen_at: Optional[str] = None
    last_seen_at: Optional[str] = None
    is_match: bool = False
    match_reason: str = ""
    sent_to_telegram: bool = False
    sent_at: Optional[str] = None


class FilterConfig(BaseModel):
    deal_types: list[str] = Field(default_factory=lambda: ["venda"])
    property_types: list[str] = Field(default_factory=lambda: ["apartamento", "casa", "sobrado"])
    min_price: Optional[float] = None
    max_price: Optional[float] = 800000.0
    ignore_price_on_request: bool = True
    min_bedrooms: Optional[int] = None
    min_suites: Optional[int] = None
    min_parking: Optional[int] = None
    min_area_m2: Optional[float] = None
    max_area_m2: Optional[float] = None
    neighborhoods_include: list[str] = Field(default_factory=list)
    neighborhoods_exclude: list[str] = Field(default_factory=list)
    keywords_include: list[str] = Field(default_factory=list)
    keywords_exclude: list[str] = Field(default_factory=lambda: ["leilão", "leilao", "terreno sem casa"])
    only_maringa: bool = True


class TelegramConfig(BaseModel):
    bot_token: str = ""
    chat_id: str = ""
    enabled: bool = False
    send_photos: bool = True
    max_per_cycle: int = 10


class SchedulerConfig(BaseModel):
    enabled: bool = True
    interval_minutes: int = 30
    pages_per_source: int = 2
    silent_first_run: bool = False


class SourceConfig(BaseModel):
    id: str
    name: str
    scraper_type: str  # chavesnamao, silvioiwata, lelo, cidadeverde, sub100_site, kenlo, generic
    base_url: str
    enabled: bool = True
    is_custom: bool = False
    notes: str = ""


class AppConfig(BaseModel):
    filters: FilterConfig = Field(default_factory=FilterConfig)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)


class RunLog(BaseModel):
    id: Optional[int] = None
    started_at: str
    finished_at: Optional[str] = None
    status: str = "running"  # running, ok, error
    total_scraped: int = 0
    new_listings: int = 0
    matched_listings: int = 0
    sent_count: int = 0
    errors: list[str] = Field(default_factory=list)
    dry_run: bool = False


class CreateCustomSourceRequest(BaseModel):
    name: str
    scraper_type: Literal["sub100_site", "kenlo", "praedium", "generic"] = "generic"
    base_url: str
    notes: str = ""


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
