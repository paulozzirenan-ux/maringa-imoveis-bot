from __future__ import annotations

import asyncio
import logging

import httpx

from app.database import Database
from app.filters import evaluate_listing
from app.models import Listing, RunLog
from app.scrapers.registry import build_scraper
from app.telegram_bot import send_listing_to_telegram

logger = logging.getLogger(__name__)


class MonitorService:
    def __init__(self, db: Database):
        self.db = db
        self._lock = asyncio.Lock()
        self.is_running = False

    async def run_cycle(self, dry_run: bool = False) -> RunLog:
        if self._lock.locked():
            raise RuntimeError("Uma varredura já está em andamento. Aguarde concluir.")

        async with self._lock:
            self.is_running = True
            log_id = self.db.create_run_log(dry_run=dry_run)
            errors: list[str] = []
            total_scraped = 0
            new_listings = 0
            matched_listings = 0
            sent_count = 0

            try:
                config = self.db.get_config()
                sources = [s for s in self.db.list_sources() if s.enabled]
                was_empty_db = not self.db.has_any_listings()
                silent_seed = was_empty_db and config.scheduler.silent_first_run

                deal_types = [d for d in config.filters.deal_types if d in ("venda", "aluguel")] or ["venda"]
                prop_types = list(config.filters.property_types)
                max_pages = max(1, min(5, config.scheduler.pages_per_source))

                async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
                    tasks = [
                        self._scrape_one(client, src, deal_types, prop_types, max_pages, config.filters)
                        for src in sources
                    ]
                    results = await asyncio.gather(*tasks)

                pending_to_send: list[Listing] = []
                for src, items, err in results:
                    if err:
                        errors.append(f"{src.name}: {err}")
                    total_scraped += len(items)
                    for item in items:
                        ok, reason = evaluate_listing(item, config.filters)
                        item.is_match = ok
                        item.match_reason = reason

                        if silent_seed:
                            item.sent_to_telegram = True

                        is_new, already_sent = self.db.upsert_listing(item)
                        if is_new:
                            new_listings += 1
                        if ok:
                            matched_listings += 1
                            if not already_sent and not silent_seed:
                                pending_to_send.append(item)

                # Send matched & unsent listings to Telegram
                can_send = (
                    not dry_run
                    and not silent_seed
                    and config.telegram.enabled
                    and bool(config.telegram.bot_token.strip())
                    and bool(config.telegram.chat_id.strip())
                )
                if can_send and pending_to_send:
                    max_batch = max(1, config.telegram.max_per_cycle)
                    old_chat_id = config.telegram.chat_id
                    for item in pending_to_send[:max_batch]:
                        ok, msg = await send_listing_to_telegram(item, config.telegram)
                        if config.telegram.chat_id != old_chat_id:
                            old_chat_id = config.telegram.chat_id
                            self.db.save_config(config)
                        if ok:
                            self.db.mark_sent(item.uid)
                            sent_count += 1
                            # Gentle pacing to respect Telegram group rate limits
                            await asyncio.sleep(1.1)
                        else:
                            errors.append(f"Telegram ({item.title[:35]}): {msg}")
                            # Stop batch on auth/chat errors
                            if any(w in msg.lower() for w in ("unauthorized", "chat not found", "forbidden")):
                                break

                status = "ok" if not errors else ("partial" if total_scraped > 0 else "error")
                self.db.finish_run_log(
                    log_id=log_id,
                    status=status,
                    total_scraped=total_scraped,
                    new_listings=new_listings,
                    matched_listings=matched_listings,
                    sent_count=sent_count,
                    errors=errors,
                )
            except Exception as exc:
                logger.exception("Erro fatal na varredura")
                errors.append(str(exc))
                self.db.finish_run_log(
                    log_id=log_id,
                    status="error",
                    total_scraped=total_scraped,
                    new_listings=new_listings,
                    matched_listings=matched_listings,
                    sent_count=sent_count,
                    errors=errors,
                )
            finally:
                self.is_running = False

            logs = self.db.list_run_logs(limit=1)
            return logs[0]

    async def _scrape_one(self, client, src, deal_types, prop_types, max_pages, filters=None):
        try:
            scraper = build_scraper(src, filters=filters)
            items = await scraper.scrape(
                client=client,
                deal_types=deal_types,
                property_types=prop_types,
                max_pages=max_pages,
            )
            logger.info("Fonte %s: %d imóveis coletados", src.name, len(items))
            return src, items, ""
        except Exception as exc:
            logger.warning("Erro na fonte %s: %s", src.name, exc)
            return src, [], str(exc)
