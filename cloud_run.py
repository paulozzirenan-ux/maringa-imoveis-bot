from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from dotenv import load_dotenv

from app.cloud_config import CONFIG_FILE, load_cloud_config
from app.database import DEFAULT_SOURCES
from app.filters import evaluate_listing
from app.models import Listing, TelegramConfig
from app.scrapers.registry import build_scraper
from app.telegram_bot import send_listing_to_telegram

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("cloud-monitor")

ROOT_DIR = Path(__file__).resolve().parent
STATE_FILE = ROOT_DIR / "cloud_state" / "sent_ids.json"
RETENTION_DAYS = 180


def load_sent_state(path: Path = STATE_FILE) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        sent = data.get("sent", {})
        if isinstance(sent, dict):
            return {str(k): str(v) for k, v in sent.items()}
    except Exception as exc:
        logger.warning("Não foi possível ler %s (%s); iniciando estado vazio.", path, exc)
    return {}


def save_sent_state(sent: dict[str, str], path: Path = STATE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cutoff = (datetime.now() - timedelta(days=RETENTION_DAYS)).isoformat(timespec="seconds")
    pruned = {k: v for k, v in sorted(sent.items()) if v >= cutoff}
    payload = {"sent": pruned}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


async def scrape_source(client: httpx.AsyncClient, src, deal_types, prop_types, max_pages, filters=None) -> tuple[str, list[Listing], str]:
    try:
        scraper = build_scraper(src, filters=filters)
        items = await scraper.scrape(
            client=client,
            deal_types=deal_types,
            property_types=prop_types,
            max_pages=max_pages,
        )
        logger.info("Fonte %-38s -> %d imóveis", src.name, len(items))
        return src.name, items, ""
    except Exception as exc:
        logger.warning("Erro na fonte %s: %s", src.name, exc)
        return src.name, [], str(exc)


async def run_cloud_cycle(dry_run: bool = False, seed_only: bool = False) -> int:
    load_dotenv()
    if not CONFIG_FILE.exists():
        logger.error("Arquivo config.json não encontrado em %s", CONFIG_FILE)
        return 1

    cfg, sources = load_cloud_config(CONFIG_FILE)
    active_sources = [s for s in (sources or DEFAULT_SOURCES) if s.enabled]

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    tg_cfg = TelegramConfig(
        bot_token=bot_token,
        chat_id=chat_id,
        enabled=bool(bot_token and chat_id),
        send_photos=cfg.telegram.send_photos,
        max_per_cycle=cfg.telegram.max_per_cycle,
    )

    if not dry_run and not seed_only and not tg_cfg.enabled:
        logger.error(
            "TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID não configurados! "
            "Cadastre ambos em Settings -> Secrets and variables -> Actions no GitHub."
        )
        return 1

    sent_map = load_sent_state(STATE_FILE)
    was_empty_state = len(sent_map) == 0
    silent_seed = seed_only or (was_empty_state and cfg.scheduler.silent_first_run)

    deal_types = [d for d in cfg.filters.deal_types if d in ("venda", "aluguel")] or ["venda"]
    prop_types = list(cfg.filters.property_types)
    max_pages = max(1, min(5, cfg.scheduler.pages_per_source))

    logger.info(
        "Iniciando varredura na nuvem | fontes=%d | negócio=%s | tipos=%s | dry_run=%s | seed=%s",
        len(active_sources),
        deal_types,
        prop_types,
        dry_run,
        silent_seed,
    )

    async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
        results = await asyncio.gather(
            *(scrape_source(client, s, deal_types, prop_types, max_pages, cfg.filters) for s in active_sources)
        )

    total_scraped = 0
    matched_new: list[Listing] = []
    seen_in_cycle: set[str] = set()
    now_str = datetime.now().isoformat(timespec="seconds")

    for _, items, _ in results:
        total_scraped += len(items)
        for item in items:
            if item.uid in seen_in_cycle:
                continue
            seen_in_cycle.add(item.uid)

            ok, reason = evaluate_listing(item, cfg.filters)
            item.is_match = ok
            item.match_reason = reason

            if ok and item.uid not in sent_map:
                matched_new.append(item)

    logger.info("Resumo: %d coletados | %d novos interessantes", total_scraped, len(matched_new))

    if silent_seed:
        for item in matched_new:
            sent_map[item.uid] = now_str
        save_sent_state(sent_map, STATE_FILE)
        logger.info("Modo carga inicial (seed): %d imóveis marcados como vistos sem enviar.", len(matched_new))
        return 0

    if dry_run:
        for item in matched_new[:10]:
            logger.info(
                "  [MATCH] %s | %s | %s | %s (%s)",
                item.price_text,
                item.property_type,
                item.neighborhood or item.city,
                item.title[:60],
                item.source_name,
            )
        logger.info("Modo dry_run finalizado (nenhuma mensagem enviada e estado não alterado).")
        return 0

    sent_count = 0
    max_batch = max(1, tg_cfg.max_per_cycle)
    for item in matched_new[:max_batch]:
        ok, msg = await send_listing_to_telegram(item, tg_cfg)
        if ok:
            sent_map[item.uid] = now_str
            sent_count += 1
            logger.info("Enviado (%d/%d): %s — %s", sent_count, min(len(matched_new), max_batch), item.price_text, item.title[:50])
            await asyncio.sleep(1.1)
        else:
            logger.error("Falha ao enviar '%s': %s", item.title[:45], msg)
            if any(w in msg.lower() for w in ("unauthorized", "chat not found", "forbidden")):
                break

    if sent_count > 0:
        save_sent_state(sent_map, STATE_FILE)

    logger.info("Concluído! %d anúncio(s) enviado(s) ao grupo do Telegram.", sent_count)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Execução única na nuvem (GitHub Actions) do Monitor Maringá-PR")
    parser.add_argument("--dry-run", action="store_true", help="Testa busca e filtros sem enviar ao Telegram")
    parser.add_argument("--seed-only", action="store_true", help="Marca imóveis atuais como vistos sem enviar")
    args = parser.parse_args()

    dry_env = os.getenv("DRY_RUN", "").lower() in ("1", "true", "yes")
    seed_env = os.getenv("SEED_ONLY", "").lower() in ("1", "true", "yes")

    code = asyncio.run(run_cloud_cycle(dry_run=args.dry_run or dry_env, seed_only=args.seed_only or seed_env))
    sys.exit(code)


if __name__ == "__main__":
    main()
