from __future__ import annotations

import html
import logging
from typing import Any

import httpx

from app.models import Listing, TelegramConfig

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"

PROP_LABELS = {
    "apartamento": "🏢 Apartamento",
    "casa": "🏠 Casa",
    "sobrado": "🏡 Sobrado",
    "terreno": "📐 Terreno",
    "comercial": "🏪 Comercial",
    "outro": "🏘️ Imóvel",
}

DEAL_LABELS = {
    "venda": "Venda",
    "aluguel": "Aluguel",
}


def format_brl(value: float | None, fallback: str = "") -> str:
    if value is not None and value > 0:
        formatted = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        if formatted.endswith(",00"):
            formatted = formatted[:-3]
        return f"R$ {formatted}"
    return fallback or "Sob consulta"


def format_listing_caption(item: Listing) -> str:
    prop_label = PROP_LABELS.get(item.property_type, "🏘️ Imóvel")
    deal_label = DEAL_LABELS.get(item.deal_type, "Venda")
    price_str = format_brl(item.price, item.price_text)

    title_safe = html.escape(item.title.strip()[:220])
    source_safe = html.escape(item.source_name)
    loc_parts = [p for p in [item.neighborhood, f"{item.city}/PR" if item.city else "Maringá/PR"] if p]
    loc_str = html.escape(" — ".join(loc_parts))

    specs: list[str] = []
    if item.bedrooms:
        specs.append(f"🛏 {item.bedrooms} {'quarto' if item.bedrooms == 1 else 'quartos'}")
    if item.suites:
        specs.append(f"🚿 {item.suites} {'suíte' if item.suites == 1 else 'suítes'}")
    if item.bathrooms and not item.suites:
        specs.append(f"🚽 {item.bathrooms} {'banh.' if item.bathrooms == 1 else 'banhs.'}")
    if item.parking:
        specs.append(f"🚗 {item.parking} {'vaga' if item.parking == 1 else 'vagas'}")
    if item.area_m2:
        area_str = f"{item.area_m2:.0f}" if item.area_m2 == int(item.area_m2) else f"{item.area_m2:.1f}".replace(".", ",")
        specs.append(f"📏 {area_str} m² úteis")

    lines = [
        f"<b>{prop_label} • {deal_label}</b>",
        f"<b>{title_safe}</b>",
        "",
        f"💰 <b>{html.escape(price_str)}</b>",
        f"📍 {loc_str}",
    ]
    if item.address and item.address.lower() not in item.neighborhood.lower():
        lines.append(f"🗺 {html.escape(item.address[:120])}")
    if specs:
        lines.append(" • ".join(specs))

    lines.append("")
    lines.append(f"🏷 Fonte: <i>{source_safe}</i>")
    if item.external_id:
        lines.append(f"🔎 Cód.: <code>{html.escape(item.external_id)}</code>")

    caption = "\n".join(lines)
    # Telegram photo caption limit is 1024 chars
    if len(caption) > 1000:
        caption = caption[:997] + "..."
    return caption


async def _post_with_migration(
    client: httpx.AsyncClient,
    token: str,
    method: str,
    payload: dict[str, Any],
    cfg: TelegramConfig,
) -> tuple[httpx.Response, dict[str, Any]]:
    resp = await client.post(f"{TELEGRAM_API_BASE}/bot{token}/{method}", json=payload)
    data = resp.json()
    migrate_id = (data.get("parameters") or {}).get("migrate_to_chat_id")
    if not data.get("ok") and migrate_id is not None:
        new_id = str(migrate_id)
        logger.info("Grupo migrado para supergrupo! Atualizando chat_id %s -> %s", cfg.chat_id, new_id)
        cfg.chat_id = new_id
        payload = {**payload, "chat_id": new_id}
        resp = await client.post(f"{TELEGRAM_API_BASE}/bot{token}/{method}", json=payload)
        data = resp.json()
    return resp, data


async def send_listing_to_telegram(item: Listing, cfg: TelegramConfig) -> tuple[bool, str]:
    token = cfg.bot_token.strip()
    chat_id = cfg.chat_id.strip()
    if not token or not chat_id:
        return False, "Token do Bot ou Chat ID do grupo não configurados."

    caption = format_listing_caption(item)
    reply_markup = {
        "inline_keyboard": [[{"text": "🔗 Ver anúncio completo", "url": item.url}]]
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        # Try sending with photo if enabled and available
        if cfg.send_photos and item.image_url and item.image_url.startswith("http"):
            try:
                resp, data = await _post_with_migration(
                    client,
                    token,
                    "sendPhoto",
                    {
                        "chat_id": cfg.chat_id.strip(),
                        "photo": item.image_url,
                        "caption": caption,
                        "parse_mode": "HTML",
                        "reply_markup": reply_markup,
                    },
                    cfg,
                )
                if resp.status_code == 200 and data.get("ok"):
                    return True, "Enviado com foto"
                logger.warning("sendPhoto falhou (%s), tentando sendMessage...", data.get("description"))
            except Exception as exc:
                logger.warning("Erro em sendPhoto (%s), tentando sendMessage...", exc)

        # Fallback to text message
        try:
            resp, data = await _post_with_migration(
                client,
                token,
                "sendMessage",
                {
                    "chat_id": cfg.chat_id.strip(),
                    "text": f"{caption}\n\n🔗 {html.escape(item.url)}",
                    "parse_mode": "HTML",
                    "disable_web_page_preview": False,
                    "reply_markup": reply_markup,
                },
                cfg,
            )
            if resp.status_code == 200 and data.get("ok"):
                return True, "Enviado como texto"
            return False, data.get("description") or f"HTTP {resp.status_code}"
        except Exception as exc:
            return False, str(exc)


async def send_test_message(cfg: TelegramConfig) -> tuple[bool, str]:
    token = cfg.bot_token.strip()
    chat_id = cfg.chat_id.strip()
    if not token or not chat_id:
        return False, "Preencha o Bot Token e o Chat ID do grupo antes de testar."

    text = (
        "✅ <b>Monitor de Imóveis Maringá-PR conectado!</b>\n\n"
        "A partir de agora, todos os anúncios novos que atenderem aos seus filtros "
        "no painel de controle serão enviados automaticamente neste grupo."
    )
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp, data = await _post_with_migration(
                client,
                token,
                "sendMessage",
                {"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
                cfg,
            )
            if resp.status_code == 200 and data.get("ok"):
                return True, f"Mensagem de teste enviada com sucesso ao grupo ({cfg.chat_id})!"
            return False, data.get("description") or f"Erro HTTP {resp.status_code}"
    except Exception as exc:
        return False, f"Erro de conexão com o Telegram: {exc}"


async def detect_chats(bot_token: str) -> tuple[bool, list[dict[str, Any]], str]:
    """Query getUpdates so the user can pick their Telegram group Chat ID in one click."""
    token = bot_token.strip()
    if not token:
        return False, [], "Informe primeiro o Bot Token."

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{TELEGRAM_API_BASE}/bot{token}/getUpdates")
            data = resp.json()
            if resp.status_code != 200 or not data.get("ok"):
                return False, [], data.get("description") or f"Erro HTTP {resp.status_code}"

            chats: dict[int, dict[str, Any]] = {}
            for upd in data.get("result", []):
                for key in ("message", "edited_message", "channel_post", "my_chat_member", "chat_member"):
                    obj = upd.get(key)
                    if obj and isinstance(obj, dict) and "chat" in obj:
                        chat = obj["chat"]
                        cid = chat.get("id")
                        if cid is not None:
                            chats[cid] = {
                                "id": str(cid),
                                "title": chat.get("title")
                                or f"{chat.get('first_name', '')} {chat.get('last_name', '')}".strip()
                                or chat.get("username")
                                or str(cid),
                                "type": chat.get("type", "unknown"),
                            }
            chat_list = list(chats.values())
            if not chat_list:
                return (
                    True,
                    [],
                    "Nenhum grupo detectado ainda. Adicione o bot ao grupo, envie uma mensagem (ex: /start) e clique em Detectar novamente.",
                )
            return True, chat_list, f"{len(chat_list)} chat(s) detectado(s)!"
    except Exception as exc:
        return False, [], f"Erro ao consultar Telegram: {exc}"
