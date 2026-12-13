from __future__ import annotations

import unicodedata
from app.models import FilterConfig, Listing


def normalize_text(text: str) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).strip()


def evaluate_listing(listing: Listing, cfg: FilterConfig) -> tuple[bool, str]:
    """
    Evaluate whether a listing matches the user's FilterConfig.
    Returns (is_match, human_readable_reason).
    """
    # 1. City check (Maringá-PR)
    if cfg.only_maringa:
        city_norm = normalize_text(listing.city)
        full_loc = normalize_text(f"{listing.city} {listing.address} {listing.title} {listing.url}")
        if city_norm and "maringa" not in city_norm and "maringa" not in full_loc:
            return False, f"Outra cidade ({listing.city})"

    # 2. Deal type (venda / aluguel)
    if cfg.deal_types and listing.deal_type not in cfg.deal_types:
        return False, f"Negócio '{listing.deal_type}' fora do filtro"

    # 3. Property type
    if cfg.property_types:
        allowed = set(cfg.property_types)
        # Treat sobrado as casa if user enabled casa (or vice-versa when labeled ambiguously)
        if listing.property_type not in allowed:
            return False, f"Tipo '{listing.property_type}' fora do filtro"

    # 4. Price
    if listing.price is None or listing.price <= 0:
        if cfg.ignore_price_on_request:
            return False, "Preço sob consulta (ignorado)"
    else:
        if cfg.min_price is not None and listing.price < cfg.min_price:
            return False, f"Preço abaixo do mínimo (R$ {listing.price:,.0f})"
        if cfg.max_price is not None and listing.price > cfg.max_price:
            return False, f"Preço acima do máximo (R$ {listing.price:,.0f})"

    # 5. Bedrooms / Suites / Parking
    if cfg.min_bedrooms is not None and cfg.min_bedrooms > 0:
        if listing.bedrooms is not None and listing.bedrooms < cfg.min_bedrooms:
            return False, f"Menos de {cfg.min_bedrooms} quartos ({listing.bedrooms})"
        if listing.bedrooms is None:
            return False, f"Quantidade de quartos não informada (mín. {cfg.min_bedrooms})"

    if cfg.min_suites is not None and cfg.min_suites > 0:
        if listing.suites is None or listing.suites < cfg.min_suites:
            return False, f"Menos de {cfg.min_suites} suítes"

    if cfg.min_parking is not None and cfg.min_parking > 0:
        if listing.parking is None or listing.parking < cfg.min_parking:
            return False, f"Menos de {cfg.min_parking} vagas"

    # 6. Area (somente área útil / privativa)
    if cfg.min_area_m2 is not None and cfg.min_area_m2 > 0:
        if listing.area_m2 is None or listing.area_m2 < cfg.min_area_m2:
            return False, f"Área útil menor que {cfg.min_area_m2:.0f} m²"
    if cfg.max_area_m2 is not None and cfg.max_area_m2 > 0:
        if listing.area_m2 is not None and listing.area_m2 > cfg.max_area_m2:
            return False, f"Área útil maior que {cfg.max_area_m2:.0f} m²"

    # 7. Neighborhoods include / exclude
    neigh_blob = normalize_text(f"{listing.neighborhood} {listing.address} {listing.title}")
    if cfg.neighborhoods_exclude:
        for bad in cfg.neighborhoods_exclude:
            bad_norm = normalize_text(bad)
            if bad_norm and bad_norm in neigh_blob:
                return False, f"Bairro bloqueado ({bad})"

    if cfg.neighborhoods_include:
        matched_neigh = any(
            normalize_text(good) in neigh_blob for good in cfg.neighborhoods_include if normalize_text(good)
        )
        if not matched_neigh:
            return False, f"Bairro '{listing.neighborhood or 'não informado'}' fora da lista desejada"

    # 8. Keywords include / exclude
    text_blob = normalize_text(
        f"{listing.title} {listing.description} {listing.neighborhood} {listing.address}"
    )
    if cfg.keywords_exclude:
        for bad_kw in cfg.keywords_exclude:
            kw_norm = normalize_text(bad_kw)
            if kw_norm and kw_norm in text_blob:
                return False, f"Contém termo bloqueado ('{bad_kw}')"

    if cfg.keywords_include:
        matched_kw = any(
            normalize_text(good_kw) in text_blob for good_kw in cfg.keywords_include if normalize_text(good_kw)
        )
        if not matched_kw:
            return False, "Não contém nenhuma palavra-chave desejada"

    return True, "Interessante (atende todos os filtros)"
