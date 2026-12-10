from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.cloud_config import CONFIG_FILE, export_cloud_config, import_cloud_config
from app.database import Database
from app.filters import evaluate_listing
from app.models import AppConfig, CreateCustomSourceRequest, SourceConfig
from app.monitor import MonitorService
from app.telegram_bot import detect_chats, send_listing_to_telegram, send_test_message

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("maringa-bot")

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
WEB_DIR = ROOT_DIR / "web"

db = Database(DATA_DIR / "maringa_imoveis.db")
monitor = MonitorService(db)
scheduler = AsyncIOScheduler()
JOB_ID = "maringa_monitor_job"


async def _scheduled_scan() -> None:
    if monitor.is_running:
        return
    logger.info("Iniciando varredura agendada...")
    await monitor.run_cycle(dry_run=False)


def sync_scheduler() -> None:
    cfg = db.get_config().scheduler
    existing = scheduler.get_job(JOB_ID)
    if existing:
        scheduler.remove_job(JOB_ID)

    if cfg.enabled:
        minutes = max(5, int(cfg.interval_minutes))
        scheduler.add_job(
            _scheduled_scan,
            trigger="interval",
            minutes=minutes,
            id=JOB_ID,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        logger.info("Agendamento ativo: varredura a cada %d minutos.", minutes)
    else:
        logger.info("Agendamento automático desativado.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        if import_cloud_config(db):
            logger.info("Filtros e fontes carregados automaticamente de %s.", CONFIG_FILE.name)
            db.reevaluate_all_listings(lambda item: evaluate_listing(item, db.get_config().filters))
    except Exception:
        logger.exception("Falha ao importar %s na inicialização; mantendo banco local.", CONFIG_FILE.name)
    scheduler.start()
    sync_scheduler()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="Monitor de Imóveis Maringá-PR", lifespan=lifespan)


# ---------- Static Web UI ----------
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
async def index():
    return FileResponse(WEB_DIR / "index.html")


# ---------- Status & Stats ----------
@app.get("/api/status")
async def get_status():
    job = scheduler.get_job(JOB_ID)
    next_run = job.next_run_time.isoformat() if (job and job.next_run_time) else None
    return {
        "is_running": monitor.is_running,
        "next_run_at": next_run,
        "stats": db.get_stats(),
        "logs": [l.model_dump() for l in db.list_run_logs(limit=15)],
    }


# ---------- Config ----------
@app.get("/api/config")
async def get_config():
    return db.get_config().model_dump()


@app.put("/api/config")
async def update_config(payload: AppConfig):
    saved = db.save_config(payload)
    export_cloud_config(db)
    total, matched = db.reevaluate_all_listings(lambda item: evaluate_listing(item, saved.filters))
    sync_scheduler()
    return {
        "ok": True,
        "config": saved.model_dump(),
        "reevaluated_total": total,
        "reevaluated_matches": matched,
    }


@app.get("/api/cloud-config/download")
async def download_cloud_config():
    export_cloud_config(db)
    return FileResponse(CONFIG_FILE, filename="config.json", media_type="application/json")


# ---------- Sources ----------
@app.get("/api/sources")
async def list_sources():
    return [s.model_dump() for s in db.list_sources()]


@app.patch("/api/sources/{source_id}")
async def toggle_source(source_id: str, enabled: bool = Query(...)):
    ok = db.set_source_enabled(source_id, enabled)
    if not ok:
        raise HTTPException(status_code=404, detail="Fonte não encontrada")
    export_cloud_config(db)
    return {"ok": True, "id": source_id, "enabled": enabled}


@app.post("/api/sources")
async def create_custom_source(req: CreateCustomSourceRequest):
    url = req.base_url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    slug = re.sub(r"[^a-z0-9]+", "_", req.name.lower()).strip("_")[:28] or "custom"
    source_id = f"custom_{slug}"

    existing_ids = {s.id for s in db.list_sources()}
    suffix = 2
    final_id = source_id
    while final_id in existing_ids:
        final_id = f"{source_id}_{suffix}"
        suffix += 1

    src = SourceConfig(
        id=final_id,
        name=req.name.strip(),
        scraper_type=req.scraper_type,
        base_url=url.rstrip("/"),
        enabled=True,
        is_custom=True,
        notes=req.notes.strip() or f"Site personalizado ({req.scraper_type})",
    )
    db.add_source(src)
    export_cloud_config(db)
    return src.model_dump()


@app.delete("/api/sources/{source_id}")
async def delete_source(source_id: str):
    ok = db.delete_custom_source(source_id)
    if not ok:
        raise HTTPException(status_code=400, detail="Só é possível remover fontes personalizadas.")
    export_cloud_config(db)
    return {"ok": True}


# ---------- Listings ----------
@app.get("/api/listings")
async def get_listings(
    view: str = Query("matches", pattern="^(matches|sent|pending|all)$"),
    source_id: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(120, ge=1, le=500),
):
    items = db.list_listings(view=view, source_id=source_id or None, search=search or None, limit=limit)
    return [i.model_dump() for i in items]


@app.post("/api/listings/{uid:path}/send")
async def send_single_listing(uid: str):
    item = db.get_listing(uid)
    if not item:
        raise HTTPException(status_code=404, detail="Imóvel não encontrado")
    app_cfg = db.get_config()
    old_chat_id = app_cfg.telegram.chat_id
    ok, msg = await send_listing_to_telegram(item, app_cfg.telegram)
    if app_cfg.telegram.chat_id != old_chat_id:
        db.save_config(app_cfg)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    db.mark_sent(uid)
    return {"ok": True, "message": msg}


@app.post("/api/listings/mark-all-seen")
async def mark_all_seen():
    updated = db.mark_all_as_sent()
    return {"ok": True, "updated": updated}


# ---------- Manual Scan & Telegram Helpers ----------
@app.post("/api/scan")
async def trigger_scan(dry_run: bool = Query(False)):
    if monitor.is_running:
        raise HTTPException(status_code=409, detail="Uma varredura já está em andamento.")
    log = await monitor.run_cycle(dry_run=dry_run)
    return log.model_dump()


@app.post("/api/telegram/test")
async def telegram_test():
    app_cfg = db.get_config()
    old_chat_id = app_cfg.telegram.chat_id
    ok, msg = await send_test_message(app_cfg.telegram)
    if app_cfg.telegram.chat_id != old_chat_id:
        db.save_config(app_cfg)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


@app.post("/api/telegram/detect-chats")
async def telegram_detect_chats(bot_token: Optional[str] = Query(None)):
    token = (bot_token or db.get_config().telegram.bot_token).strip()
    ok, chats, msg = await detect_chats(token)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "chats": chats, "message": msg}
