from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

from app.models import AppConfig, Listing, RunLog, SourceConfig, now_iso


DEFAULT_SOURCES: list[SourceConfig] = [
    SourceConfig(
        id="chavesnamao",
        name="Chaves na Mão (Agregador Maringá)",
        scraper_type="chavesnamao",
        base_url="https://www.chavesnamao.com.br",
        enabled=True,
        notes="Agregador com milhares de anúncios de diversas imobiliárias de Maringá-PR.",
    ),
    SourceConfig(
        id="silvioiwata",
        name="Silvio Iwata Imóveis",
        scraper_type="silvioiwata",
        base_url="https://www.silvioiwata.com.br",
        enabled=True,
        notes="Uma das maiores e mais tradicionais imobiliárias de Maringá.",
    ),
    SourceConfig(
        id="lelo",
        name="Lélo Imóveis",
        scraper_type="lelo",
        base_url="https://www.leloimoveis.com.br",
        enabled=True,
        notes="Imobiliária tradicional em Maringá desde 1989.",
    ),
    SourceConfig(
        id="cidadeverde",
        name="Imobiliária Cidade Verde",
        scraper_type="cidadeverde",
        base_url="https://www.imobiliariacidadeverde.com.br",
        enabled=True,
        notes="Ampla carteira de apartamentos e casas em Maringá.",
    ),
    SourceConfig(
        id="massaru",
        name="Massaru Imóveis (Rede Sub100)",
        scraper_type="sub100_site",
        base_url="https://www.massaruimoveis.com.br",
        enabled=True,
        notes="Imobiliária tradicional de Maringá na plataforma Sub100.",
    ),
    SourceConfig(
        id="paiaguas",
        name="Imobiliária Paiaguás (Rede Sub100)",
        scraper_type="sub100_site",
        base_url="https://www.imobiliariapaiaguas.com.br",
        enabled=True,
        notes="Forte atuação em Zona 01, Zona 07 e lançamentos em Maringá.",
    ),
    SourceConfig(
        id="idealmaringa",
        name="Ideal Maringá Imóveis (Rede Sub100)",
        scraper_type="sub100_site",
        base_url="https://www.idealimoveismga.com.br",
        enabled=True,
        notes="Imóveis residenciais e condomínios em Maringá (plataforma Sub100).",
    ),
    SourceConfig(
        id="sandri",
        name="Imobiliária Sandri (Rede Kenlo)",
        scraper_type="kenlo",
        base_url="https://www.sandri.com.br",
        enabled=True,
        notes="Imobiliária tradicional em Maringá na plataforma Kenlo.",
    ),
    SourceConfig(
        id="ingaville",
        name="Ingaville Imóveis (Rede Kenlo)",
        scraper_type="kenlo",
        base_url="https://www.ingaville.com.br",
        enabled=True,
        notes="Apartamentos, casas e Eurogarden em Maringá (plataforma Kenlo).",
    ),
    SourceConfig(
        id="abrao",
        name="Imobiliária Abrão (Rede Kenlo)",
        scraper_type="kenlo",
        base_url="https://www.imobiliariaabrao.com.br",
        enabled=True,
        notes="Imobiliária de Maringá na plataforma Kenlo.",
    ),
    SourceConfig(
        id="somaimob",
        name="Soma Soluções Imobiliárias (Praedium)",
        scraper_type="praedium",
        base_url="https://somaimob.com.br",
        enabled=True,
        notes="Apartamentos, casas e sobrados em Maringá (plataforma Praedium).",
    ),
]


class Database:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_defaults()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sources (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    scraper_type TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    is_custom INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS listings (
                    uid TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    external_id TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    deal_type TEXT NOT NULL DEFAULT 'venda',
                    property_type TEXT NOT NULL DEFAULT 'outro',
                    price REAL,
                    price_text TEXT NOT NULL DEFAULT '',
                    neighborhood TEXT NOT NULL DEFAULT '',
                    city TEXT NOT NULL DEFAULT 'Maringá',
                    address TEXT NOT NULL DEFAULT '',
                    bedrooms INTEGER,
                    suites INTEGER,
                    bathrooms INTEGER,
                    parking INTEGER,
                    area_m2 REAL,
                    image_url TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    is_match INTEGER NOT NULL DEFAULT 0,
                    match_reason TEXT NOT NULL DEFAULT '',
                    sent_to_telegram INTEGER NOT NULL DEFAULT 0,
                    sent_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_listings_source ON listings(source_id);
                CREATE INDEX IF NOT EXISTS idx_listings_match ON listings(is_match, sent_to_telegram);
                CREATE INDEX IF NOT EXISTS idx_listings_seen ON listings(first_seen_at DESC);

                CREATE TABLE IF NOT EXISTS run_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    status TEXT NOT NULL,
                    total_scraped INTEGER NOT NULL DEFAULT 0,
                    new_listings INTEGER NOT NULL DEFAULT 0,
                    matched_listings INTEGER NOT NULL DEFAULT 0,
                    sent_count INTEGER NOT NULL DEFAULT 0,
                    errors TEXT NOT NULL DEFAULT '[]',
                    dry_run INTEGER NOT NULL DEFAULT 0
                );
                """
            )

    def _seed_defaults(self) -> None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'app_config'").fetchone()
            if not row:
                cfg = AppConfig()
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    ("app_config", cfg.model_dump_json(), now_iso()),
                )

            for src in DEFAULT_SOURCES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO sources (id, name, scraper_type, base_url, enabled, is_custom, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        src.id,
                        src.name,
                        src.scraper_type,
                        src.base_url,
                        1 if src.enabled else 0,
                        1 if src.is_custom else 0,
                        src.notes,
                    ),
                )

    # ---------- Config ----------
    def get_config(self) -> AppConfig:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = 'app_config'").fetchone()
            if not row:
                return AppConfig()
            return AppConfig.model_validate_json(row["value"])

    def save_config(self, config: AppConfig) -> AppConfig:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES ('app_config', ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (config.model_dump_json(), now_iso()),
            )
        return config

    # ---------- Sources ----------
    def list_sources(self) -> list[SourceConfig]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM sources ORDER BY is_custom ASC, name ASC").fetchall()
            return [
                SourceConfig(
                    id=r["id"],
                    name=r["name"],
                    scraper_type=r["scraper_type"],
                    base_url=r["base_url"],
                    enabled=bool(r["enabled"]),
                    is_custom=bool(r["is_custom"]),
                    notes=r["notes"],
                )
                for r in rows
            ]

    def set_source_enabled(self, source_id: str, enabled: bool) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE sources SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, source_id),
            )
            return cur.rowcount > 0

    def add_source(self, source: SourceConfig) -> SourceConfig:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sources (id, name, scraper_type, base_url, enabled, is_custom, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source.id,
                    source.name,
                    source.scraper_type,
                    source.base_url.rstrip("/"),
                    1 if source.enabled else 0,
                    1 if source.is_custom else 0,
                    source.notes,
                ),
            )
        return source

    def delete_custom_source(self, source_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM sources WHERE id = ? AND is_custom = 1", (source_id,))
            return cur.rowcount > 0

    def sync_sources(self, sources: list[SourceConfig]) -> None:
        if not sources:
            return
        incoming_ids = {s.id for s in sources}
        with self._connect() as conn:
            for src in sources:
                conn.execute(
                    """
                    INSERT INTO sources (id, name, scraper_type, base_url, enabled, is_custom, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name,
                        scraper_type = excluded.scraper_type,
                        base_url = excluded.base_url,
                        enabled = excluded.enabled,
                        is_custom = excluded.is_custom,
                        notes = excluded.notes
                    """,
                    (
                        src.id,
                        src.name,
                        src.scraper_type,
                        src.base_url.rstrip("/"),
                        1 if src.enabled else 0,
                        1 if src.is_custom else 0,
                        src.notes,
                    ),
                )
            existing_custom = conn.execute("SELECT id FROM sources WHERE is_custom = 1").fetchall()
            for row in existing_custom:
                if row["id"] not in incoming_ids:
                    conn.execute("DELETE FROM sources WHERE id = ? AND is_custom = 1", (row["id"],))

    # ---------- Listings ----------
    def has_any_listings(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) as c FROM listings").fetchone()
            return (row["c"] or 0) > 0

    def upsert_listing(self, item: Listing) -> tuple[bool, bool]:
        """Insert or update a listing. Returns (is_new, already_sent)."""
        ts = now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT sent_to_telegram, first_seen_at FROM listings WHERE uid = ?",
                (item.uid,),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE listings SET
                        title = ?, url = ?, deal_type = ?, property_type = ?,
                        price = ?, price_text = ?, neighborhood = ?, city = ?, address = ?,
                        bedrooms = ?, suites = ?, bathrooms = ?, parking = ?, area_m2 = ?,
                        image_url = ?, description = ?, last_seen_at = ?,
                        is_match = ?, match_reason = ?
                    WHERE uid = ?
                    """,
                    (
                        item.title,
                        item.url,
                        item.deal_type,
                        item.property_type,
                        item.price,
                        item.price_text,
                        item.neighborhood,
                        item.city,
                        item.address,
                        item.bedrooms,
                        item.suites,
                        item.bathrooms,
                        item.parking,
                        item.area_m2,
                        item.image_url,
                        item.description,
                        ts,
                        1 if item.is_match else 0,
                        item.match_reason,
                        item.uid,
                    ),
                )
                return False, bool(existing["sent_to_telegram"])
            else:
                conn.execute(
                    """
                    INSERT INTO listings (
                        uid, source_id, source_name, external_id, title, url,
                        deal_type, property_type, price, price_text, neighborhood, city, address,
                        bedrooms, suites, bathrooms, parking, area_m2, image_url, description,
                        first_seen_at, last_seen_at, is_match, match_reason, sent_to_telegram, sent_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.uid,
                        item.source_id,
                        item.source_name,
                        item.external_id,
                        item.title,
                        item.url,
                        item.deal_type,
                        item.property_type,
                        item.price,
                        item.price_text,
                        item.neighborhood,
                        item.city,
                        item.address,
                        item.bedrooms,
                        item.suites,
                        item.bathrooms,
                        item.parking,
                        item.area_m2,
                        item.image_url,
                        item.description,
                        ts,
                        ts,
                        1 if item.is_match else 0,
                        item.match_reason,
                        1 if item.sent_to_telegram else 0,
                        item.sent_at,
                    ),
                )
                return True, False

    def mark_sent(self, uid: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE listings SET sent_to_telegram = 1, sent_at = ? WHERE uid = ?",
                (now_iso(), uid),
            )

    def mark_all_as_sent(self) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE listings SET sent_to_telegram = 1, sent_at = ? WHERE sent_to_telegram = 0",
                (now_iso(),),
            )
            return cur.rowcount

    def get_listing(self, uid: str) -> Optional[Listing]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM listings WHERE uid = ?", (uid,)).fetchone()
            return self._row_to_listing(row) if row else None

    def list_listings(
        self,
        view: str = "matches",  # matches, sent, pending, all
        source_id: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 120,
    ) -> list[Listing]:
        clauses = []
        params: list[object] = []

        if view == "matches":
            clauses.append("is_match = 1")
        elif view == "sent":
            clauses.append("sent_to_telegram = 1")
        elif view == "pending":
            clauses.append("is_match = 1 AND sent_to_telegram = 0")

        if source_id:
            clauses.append("source_id = ?")
            params.append(source_id)

        if search:
            clauses.append("(title LIKE ? OR neighborhood LIKE ? OR address LIKE ? OR source_name LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like, like])

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM listings {where_sql} ORDER BY first_seen_at DESC, last_seen_at DESC LIMIT ?"
        params.append(limit)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_listing(r) for r in rows]

    def reevaluate_all_listings(self, evaluator) -> tuple[int, int]:
        """Re-apply filters across stored listings so UI updates immediately when filters change."""
        total = 0
        matched = 0
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM listings").fetchall()
            for r in rows:
                item = self._row_to_listing(r)
                ok, reason = evaluator(item)
                total += 1
                if ok:
                    matched += 1
                conn.execute(
                    "UPDATE listings SET is_match = ?, match_reason = ? WHERE uid = ?",
                    (1 if ok else 0, reason, item.uid),
                )
        return total, matched

    def get_stats(self) -> dict:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) as c FROM listings").fetchone()["c"]
            matches = conn.execute("SELECT COUNT(*) as c FROM listings WHERE is_match = 1").fetchone()["c"]
            sent = conn.execute("SELECT COUNT(*) as c FROM listings WHERE sent_to_telegram = 1").fetchone()["c"]
            pending = conn.execute(
                "SELECT COUNT(*) as c FROM listings WHERE is_match = 1 AND sent_to_telegram = 0"
            ).fetchone()["c"]
            by_source = conn.execute(
                """
                SELECT source_id, source_name,
                       COUNT(*) as total,
                       SUM(CASE WHEN is_match = 1 THEN 1 ELSE 0 END) as matches,
                       SUM(CASE WHEN sent_to_telegram = 1 THEN 1 ELSE 0 END) as sent
                FROM listings
                GROUP BY source_id, source_name
                ORDER BY total DESC
                """
            ).fetchall()
            return {
                "total": total,
                "matches": matches,
                "sent": sent,
                "pending": pending,
                "by_source": [dict(r) for r in by_source],
            }

    # ---------- Run Logs ----------
    def create_run_log(self, dry_run: bool = False) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO run_logs (started_at, status, dry_run) VALUES (?, 'running', ?)",
                (now_iso(), 1 if dry_run else 0),
            )
            return int(cur.lastrowid)

    def finish_run_log(
        self,
        log_id: int,
        status: str,
        total_scraped: int,
        new_listings: int,
        matched_listings: int,
        sent_count: int,
        errors: list[str],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE run_logs SET
                    finished_at = ?, status = ?, total_scraped = ?, new_listings = ?,
                    matched_listings = ?, sent_count = ?, errors = ?
                WHERE id = ?
                """,
                (
                    now_iso(),
                    status,
                    total_scraped,
                    new_listings,
                    matched_listings,
                    sent_count,
                    json.dumps(errors, ensure_ascii=False),
                    log_id,
                ),
            )

    def list_run_logs(self, limit: int = 20) -> list[RunLog]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM run_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [
                RunLog(
                    id=r["id"],
                    started_at=r["started_at"],
                    finished_at=r["finished_at"],
                    status=r["status"],
                    total_scraped=r["total_scraped"],
                    new_listings=r["new_listings"],
                    matched_listings=r["matched_listings"],
                    sent_count=r["sent_count"],
                    errors=json.loads(r["errors"] or "[]"),
                    dry_run=bool(r["dry_run"]),
                )
                for r in rows
            ]

    @staticmethod
    def _row_to_listing(r: sqlite3.Row) -> Listing:
        return Listing(
            uid=r["uid"],
            source_id=r["source_id"],
            source_name=r["source_name"],
            external_id=r["external_id"],
            title=r["title"],
            url=r["url"],
            deal_type=r["deal_type"],
            property_type=r["property_type"],
            price=r["price"],
            price_text=r["price_text"],
            neighborhood=r["neighborhood"],
            city=r["city"],
            address=r["address"],
            bedrooms=r["bedrooms"],
            suites=r["suites"],
            bathrooms=r["bathrooms"],
            parking=r["parking"],
            area_m2=r["area_m2"],
            image_url=r["image_url"],
            description=r["description"],
            first_seen_at=r["first_seen_at"],
            last_seen_at=r["last_seen_at"],
            is_match=bool(r["is_match"]),
            match_reason=r["match_reason"],
            sent_to_telegram=bool(r["sent_to_telegram"]),
            sent_at=r["sent_at"],
        )
