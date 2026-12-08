from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.database import Database
from app.models import AppConfig, SourceConfig

CONFIG_FILE = Path(__file__).resolve().parent.parent / "config.json"


def export_cloud_config(db: Database, path: Path = CONFIG_FILE) -> dict[str, Any]:
    """
    Exporta filtros, agendamento e fontes para config.json (SEM segredos do Telegram).
    Usado pelo GitHub Actions para rodar 24h na nuvem com exatamente os filtros do painel.
    """
    cfg = db.get_config()
    sources = db.list_sources()

    payload = {
        "filters": cfg.filters.model_dump(),
        "telegram_options": {
            "send_photos": cfg.telegram.send_photos,
            "max_per_cycle": cfg.telegram.max_per_cycle,
        },
        "scheduler": {
            "interval_minutes": cfg.scheduler.interval_minutes,
            "pages_per_source": cfg.scheduler.pages_per_source,
            "silent_first_run": cfg.scheduler.silent_first_run,
        },
        "sources": [s.model_dump() for s in sources],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def load_cloud_config(path: Path = CONFIG_FILE) -> tuple[AppConfig, list[SourceConfig]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    tg_opts = raw.get("telegram_options") or {}
    sched = raw.get("scheduler") or {}
    cfg = AppConfig.model_validate(
        {
            "filters": raw.get("filters") or {},
            "telegram": {
                "bot_token": "",
                "chat_id": "",
                "enabled": True,
                "send_photos": tg_opts.get("send_photos", True),
                "max_per_cycle": tg_opts.get("max_per_cycle", 10),
            },
            "scheduler": {
                "enabled": True,
                "interval_minutes": sched.get("interval_minutes", 30),
                "pages_per_source": sched.get("pages_per_source", 2),
                "silent_first_run": sched.get("silent_first_run", False),
            },
        }
    )
    sources = [SourceConfig.model_validate(s) for s in (raw.get("sources") or [])]
    return cfg, sources
