"""Асинхронный слой SQLite (aiosqlite): WAL, индексы, миграции.

Схема:

* ``searches``      — поиски пользователей;
* ``model_rules``   — индивидуальные лимиты цен по модели/памяти;
* ``seen_items``    — дедупликация и трекинг падения цены;
* ``user_settings`` — стоп-слова, интервал, рейтинг, прокси;
* ``blacklist``     — «скрыть модель/продавца»;
* ``search_stats``  — статистика прогонов для статуса воркера;
* ``schema_migrations`` — учёт применённых миграций.

Все публичные методы потокобезопасны (один общий коннект + asyncio.Lock),
что для SQLite с WAL и объёмов этого бота более чем достаточно.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import aiosqlite

from app.models import (
    AvitoItem,
    BlacklistEntry,
    ModelPriceRule,
    SearchTask,
    UserSettings,
    from_unix,
    to_unix,
    utcnow,
)
from app.utils.logging import get_logger

log = get_logger(__name__)

SCHEMA_VERSION: Final[int] = 1

DEFAULT_STOP_WORDS: Final[tuple[str, ...]] = (
    "на запчасти",
    "запчасти",
    "под восстановление",
    "не включается",
    "не работает",
    "разбит",
    "разбитый",
    "трещина",
    "треснул",
    "icloud",
    "айклауд",
    "заблокирован",
    "mdm",
    "байпас",
    "bypass",
    "копия",
    "реплика",
    "демо",
    "фейк",
    "fake",
    "r-sim",
    "rsim",
    "нет face id",
    "не работает true tone",
    "true tone",
    "чехол",
    "стекло",
    "коробка от",
    "пустая коробка",
    "зарядка",
    "кабель",
    "ремонт",
    "выкуп",
    "скупка",
    "обмен",
    "barter",
)

_MIGRATION_V1: Final[str] = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS searches (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL,
    target_chat_id INTEGER,
    title          TEXT    NOT NULL,
    url            TEXT    NOT NULL,
    max_price      INTEGER,
    discount_pct   REAL    NOT NULL DEFAULT 10.0,
    min_rating     REAL,
    only_private   INTEGER NOT NULL DEFAULT 0,
    is_active      INTEGER NOT NULL DEFAULT 1,
    is_initialized INTEGER NOT NULL DEFAULT 0,
    created_at     INTEGER NOT NULL,
    updated_at     INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_searches_user   ON searches(user_id);
CREATE INDEX IF NOT EXISTS idx_searches_active ON searches(is_active);

CREATE TABLE IF NOT EXISTS model_rules (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    model_key  TEXT    NOT NULL,
    max_price  INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(user_id, model_key)
);

CREATE INDEX IF NOT EXISTS idx_model_rules_user ON model_rules(user_id);

CREATE TABLE IF NOT EXISTS seen_items (
    item_id       TEXT    NOT NULL,
    search_id     INTEGER NOT NULL,
    price         INTEGER NOT NULL,
    url           TEXT    NOT NULL,
    first_seen_at INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL,
    PRIMARY KEY (item_id, search_id)
);

CREATE INDEX IF NOT EXISTS idx_seen_items_search ON seen_items(search_id);
CREATE INDEX IF NOT EXISTS idx_seen_items_item   ON seen_items(item_id);

CREATE TABLE IF NOT EXISTS user_settings (
    user_id             INTEGER PRIMARY KEY,
    stop_words_json     TEXT    NOT NULL DEFAULT '[]',
    min_rating          REAL,
    check_interval_sec  INTEGER NOT NULL DEFAULT 180,
    notify_price_drop   INTEGER NOT NULL DEFAULT 1,
    proxy_pool_json     TEXT    NOT NULL DEFAULT '[]',
    created_at          INTEGER NOT NULL,
    updated_at          INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS blacklist (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    model_key  TEXT,
    seller_key TEXT,
    comment    TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_blacklist_user ON blacklist(user_id);

CREATE TABLE IF NOT EXISTS search_stats (
    search_id      INTEGER PRIMARY KEY,
    last_run_at    INTEGER,
    last_success_at INTEGER,
    last_error     TEXT,
    error_count    INTEGER NOT NULL DEFAULT 0,
    captcha_count  INTEGER NOT NULL DEFAULT 0,
    total_runs     INTEGER NOT NULL DEFAULT 0,
    total_found    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS known_chats (
    chat_id    INTEGER PRIMARY KEY,
    title      TEXT NOT NULL DEFAULT '',
    chat_type  TEXT NOT NULL DEFAULT '',
    added_at   INTEGER NOT NULL
);
"""


@dataclass(slots=True)
class WorkerStats:
    """Агрегированная статистика для экрана «Статус воркера»."""

    last_run_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
    error_count: int = 0
    captcha_count: int = 0
    total_runs: int = 0
    total_found: int = 0
    active_searches: int = 0
    total_searches: int = 0
    seen_items: int = 0
    blacklist_entries: int = 0
    users: int = 0
    per_search: list[dict[str, Any]] = field(default_factory=list)


class Database:
    """Обёртка над aiosqlite с единым коннектом."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ #
    #                            lifecycle                               #
    # ------------------------------------------------------------------ #
    async def connect(self) -> None:
        if self._conn is not None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(self._path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA synchronous=NORMAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        await conn.execute("PRAGMA busy_timeout=5000")
        await conn.execute("PRAGMA temp_store=MEMORY")
        self._conn = conn
        await self.migrate()
        log.info("db.connected path=%s", self._path)

    async def close(self) -> None:
        if self._conn is None:
            return
        try:
            await self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception as exc:  # noqa: BLE001
            log.debug("db.checkpoint_failed error=%s", exc)
        await self._conn.close()
        self._conn = None
        log.info("db.closed path=%s", self._path)

    @property
    def connection(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected; call await db.connect() first")
        return self._conn

    @property
    def path(self) -> Path:
        return self._path

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        async with self._lock:
            conn = self.connection
            try:
                yield conn
            except BaseException:
                await conn.rollback()
                raise
            else:
                await conn.commit()

    # ------------------------------------------------------------------ #
    #                            migrations                              #
    # ------------------------------------------------------------------ #
    async def migrate(self) -> None:
        conn = self.connection
        async with self._lock:
            await conn.executescript(_MIGRATION_V1)
            async with conn.execute("SELECT MAX(version) AS v FROM schema_migrations") as cur:
                row = await cur.fetchone()
            current = int(row["v"] or 0) if row else 0
            if current < SCHEMA_VERSION:
                await conn.execute(
                    "INSERT OR REPLACE INTO schema_migrations(version, applied_at) VALUES(?, ?)",
                    (SCHEMA_VERSION, to_unix(utcnow())),
                )
            await conn.commit()
        log.info("db.migrated version=%s", max(current, SCHEMA_VERSION))

    # ------------------------------------------------------------------ #
    #                              helpers                               #
    # ------------------------------------------------------------------ #
    async def _execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        async with self._lock:
            conn = self.connection
            cur = await conn.execute(sql, tuple(params))
            await conn.commit()
            last_id = cur.lastrowid or 0
            await cur.close()
            return int(last_id)

    async def _fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[aiosqlite.Row]:
        conn = self.connection
        async with conn.execute(sql, tuple(params)) as cur:
            rows = await cur.fetchall()
        return list(rows)

    async def _fetchone(self, sql: str, params: Sequence[Any] = ()) -> aiosqlite.Row | None:
        conn = self.connection
        async with conn.execute(sql, tuple(params)) as cur:
            return await cur.fetchone()

    @staticmethod
    def _row_to_search(row: aiosqlite.Row) -> SearchTask:
        return SearchTask(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            target_chat_id=int(row["target_chat_id"])
            if row["target_chat_id"] is not None
            else None,
            title=str(row["title"]),
            url=str(row["url"]),
            max_price=int(row["max_price"]) if row["max_price"] is not None else None,
            discount_pct=float(row["discount_pct"]),
            min_rating=float(row["min_rating"]) if row["min_rating"] is not None else None,
            only_private=bool(row["only_private"]),
            is_active=bool(row["is_active"]),
            is_initialized=bool(row["is_initialized"]),
            created_at=from_unix(row["created_at"]) or utcnow(),
        )

    # ------------------------------------------------------------------ #
    #                             searches                               #
    # ------------------------------------------------------------------ #
    async def add_search(self, task: SearchTask) -> int:
        now = to_unix(utcnow()) or 0
        search_id = await self._execute(
            """
            INSERT INTO searches (
                user_id, target_chat_id, title, url, max_price, discount_pct,
                min_rating, only_private, is_active, is_initialized, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.user_id,
                task.target_chat_id,
                task.title,
                task.url,
                task.max_price,
                task.discount_pct,
                task.min_rating,
                int(task.only_private),
                int(task.is_active),
                int(task.is_initialized),
                to_unix(task.created_at) or now,
                now,
            ),
        )
        await self._execute(
            "INSERT OR IGNORE INTO search_stats(search_id) VALUES(?)",
            (search_id,),
        )
        log.info("db.search.added search_id=%s user_id=%s", search_id, task.user_id)
        return search_id

    async def get_search(self, search_id: int) -> SearchTask | None:
        row = await self._fetchone("SELECT * FROM searches WHERE id = ?", (search_id,))
        return self._row_to_search(row) if row else None

    async def get_user_search(self, user_id: int, search_id: int) -> SearchTask | None:
        row = await self._fetchone(
            "SELECT * FROM searches WHERE id = ? AND user_id = ?", (search_id, user_id)
        )
        return self._row_to_search(row) if row else None

    async def list_user_searches(self, user_id: int) -> list[SearchTask]:
        rows = await self._fetchall(
            "SELECT * FROM searches WHERE user_id = ? ORDER BY id DESC", (user_id,)
        )
        return [self._row_to_search(row) for row in rows]

    async def list_active_searches(self) -> list[SearchTask]:
        rows = await self._fetchall("SELECT * FROM searches WHERE is_active = 1 ORDER BY id ASC")
        return [self._row_to_search(row) for row in rows]

    async def list_all_searches(self) -> list[SearchTask]:
        rows = await self._fetchall("SELECT * FROM searches ORDER BY id ASC")
        return [self._row_to_search(row) for row in rows]

    async def count_user_searches(self, user_id: int) -> int:
        row = await self._fetchone(
            "SELECT COUNT(*) AS c FROM searches WHERE user_id = ?", (user_id,)
        )
        return int(row["c"]) if row else 0

    async def update_search(self, search_id: int, **fields: Any) -> None:
        allowed = {
            "target_chat_id",
            "title",
            "url",
            "max_price",
            "discount_pct",
            "min_rating",
            "only_private",
            "is_active",
            "is_initialized",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown search fields: {sorted(unknown)}")
        if not fields:
            return
        assignments: list[str] = []
        values: list[Any] = []
        for key, value in fields.items():
            assignments.append(f"{key} = ?")
            if isinstance(value, bool):
                values.append(int(value))
            else:
                values.append(value)
        assignments.append("updated_at = ?")
        values.append(to_unix(utcnow()))
        values.append(search_id)
        await self._execute(f"UPDATE searches SET {', '.join(assignments)} WHERE id = ?", values)

    async def set_search_active(self, search_id: int, active: bool) -> None:
        await self.update_search(search_id, is_active=active)

    async def mark_search_initialized(self, search_id: int) -> None:
        await self.update_search(search_id, is_initialized=True)

    async def delete_search(self, search_id: int) -> None:
        async with self._lock:
            conn = self.connection
            await conn.execute("DELETE FROM seen_items WHERE search_id = ?", (search_id,))
            await conn.execute("DELETE FROM search_stats WHERE search_id = ?", (search_id,))
            await conn.execute("DELETE FROM searches WHERE id = ?", (search_id,))
            await conn.commit()
        log.info("db.search.deleted search_id=%s", search_id)

    # ------------------------------------------------------------------ #
    #                           model rules                              #
    # ------------------------------------------------------------------ #
    async def list_model_rules(self, user_id: int) -> list[ModelPriceRule]:
        rows = await self._fetchall(
            "SELECT * FROM model_rules WHERE user_id = ? ORDER BY model_key ASC", (user_id,)
        )
        return [
            ModelPriceRule(
                id=int(row["id"]),
                user_id=int(row["user_id"]),
                model_key=str(row["model_key"]),
                max_price=int(row["max_price"]),
            )
            for row in rows
        ]

    async def get_model_rule(self, user_id: int, model_key: str) -> ModelPriceRule | None:
        row = await self._fetchone(
            "SELECT * FROM model_rules WHERE user_id = ? AND model_key = ?", (user_id, model_key)
        )
        if not row:
            return None
        return ModelPriceRule(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            model_key=str(row["model_key"]),
            max_price=int(row["max_price"]),
        )

    async def upsert_model_rule(
        self, user_id: int, model_key: str, max_price: int
    ) -> ModelPriceRule:
        await self._execute(
            """
            INSERT INTO model_rules(user_id, model_key, max_price, created_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(user_id, model_key) DO UPDATE SET max_price = excluded.max_price
            """,
            (user_id, model_key, max_price, to_unix(utcnow())),
        )
        rule = await self.get_model_rule(user_id, model_key)
        if rule is None:
            raise RuntimeError("failed to upsert model rule")
        log.info("db.rule.upserted user_id=%s key=%s price=%s", user_id, model_key, max_price)
        return rule

    async def delete_model_rule(self, user_id: int, rule_id: int) -> bool:
        async with self._lock:
            conn = self.connection
            cur = await conn.execute(
                "DELETE FROM model_rules WHERE id = ? AND user_id = ?", (rule_id, user_id)
            )
            await conn.commit()
            deleted = cur.rowcount or 0
            await cur.close()
        return deleted > 0

    # ------------------------------------------------------------------ #
    #                            seen items                              #
    # ------------------------------------------------------------------ #
    async def get_seen_price(self, item_id: str, search_id: int) -> int | None:
        row = await self._fetchone(
            "SELECT price FROM seen_items WHERE item_id = ? AND search_id = ?",
            (item_id, search_id),
        )
        return int(row["price"]) if row else None

    async def get_seen_prices(self, search_id: int) -> dict[str, int]:
        rows = await self._fetchall(
            "SELECT item_id, price FROM seen_items WHERE search_id = ?", (search_id,)
        )
        return {str(row["item_id"]): int(row["price"]) for row in rows}

    async def upsert_seen_item(self, item: AvitoItem, search_id: int) -> None:
        if item.price is None:
            return
        now = to_unix(utcnow()) or 0
        await self._execute(
            """
            INSERT INTO seen_items(item_id, search_id, price, url, first_seen_at, updated_at)
            VALUES(?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_id, search_id) DO UPDATE SET
                price = excluded.price,
                url = excluded.url,
                updated_at = excluded.updated_at
            """,
            (item.item_id, search_id, item.price, item.canonical_url(), now, now),
        )

    async def upsert_seen_items(self, items: Iterable[AvitoItem], search_id: int) -> int:
        now = to_unix(utcnow()) or 0
        rows = [
            (item.item_id, search_id, item.price, item.canonical_url(), now, now)
            for item in items
            if item.price is not None
        ]
        if not rows:
            return 0
        async with self._lock:
            conn = self.connection
            await conn.executemany(
                """
                INSERT INTO seen_items(item_id, search_id, price, url, first_seen_at, updated_at)
                VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id, search_id) DO UPDATE SET
                    price = excluded.price,
                    url = excluded.url,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
            await conn.commit()
        return len(rows)

    async def count_seen_items(self, search_id: int | None = None) -> int:
        if search_id is None:
            row = await self._fetchone("SELECT COUNT(*) AS c FROM seen_items")
        else:
            row = await self._fetchone(
                "SELECT COUNT(*) AS c FROM seen_items WHERE search_id = ?", (search_id,)
            )
        return int(row["c"]) if row else 0

    # ------------------------------------------------------------------ #
    #                          user settings                             #
    # ------------------------------------------------------------------ #
    async def get_user_settings(self, user_id: int, default_interval: int = 180) -> UserSettings:
        row = await self._fetchone("SELECT * FROM user_settings WHERE user_id = ?", (user_id,))
        if row is None:
            settings = UserSettings(
                user_id=user_id,
                stop_words=list(DEFAULT_STOP_WORDS),
                check_interval_sec=default_interval,
            )
            await self.save_user_settings(settings)
            return settings
        return UserSettings(
            user_id=int(row["user_id"]),
            stop_words=json.loads(row["stop_words_json"] or "[]"),
            min_rating=float(row["min_rating"]) if row["min_rating"] is not None else None,
            check_interval_sec=int(row["check_interval_sec"]),
            notify_price_drop=bool(row["notify_price_drop"]),
            proxy_pool=json.loads(row["proxy_pool_json"] or "[]"),
            created_at=from_unix(row["created_at"]) or utcnow(),
            updated_at=from_unix(row["updated_at"]) or utcnow(),
        )

    async def save_user_settings(self, settings: UserSettings) -> None:
        now = to_unix(utcnow()) or 0
        await self._execute(
            """
            INSERT INTO user_settings(
                user_id, stop_words_json, min_rating, check_interval_sec,
                notify_price_drop, proxy_pool_json, created_at, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                stop_words_json = excluded.stop_words_json,
                min_rating = excluded.min_rating,
                check_interval_sec = excluded.check_interval_sec,
                notify_price_drop = excluded.notify_price_drop,
                proxy_pool_json = excluded.proxy_pool_json,
                updated_at = excluded.updated_at
            """,
            (
                settings.user_id,
                settings.stop_words_json(),
                settings.min_rating,
                settings.check_interval_sec,
                int(settings.notify_price_drop),
                settings.proxy_pool_json(),
                to_unix(settings.created_at) or now,
                now,
            ),
        )

    # ------------------------------------------------------------------ #
    #                            blacklist                               #
    # ------------------------------------------------------------------ #
    async def add_blacklist(
        self,
        user_id: int,
        model_key: str | None = None,
        seller_key: str | None = None,
        comment: str = "",
    ) -> int:
        if not model_key and not seller_key:
            raise ValueError("blacklist entry requires model_key or seller_key")
        return await self._execute(
            """
            INSERT INTO blacklist(user_id, model_key, seller_key, comment, created_at)
            VALUES(?, ?, ?, ?, ?)
            """,
            (user_id, model_key, seller_key, comment, to_unix(utcnow())),
        )

    async def list_blacklist(self, user_id: int) -> list[BlacklistEntry]:
        rows = await self._fetchall(
            "SELECT * FROM blacklist WHERE user_id = ? ORDER BY id DESC", (user_id,)
        )
        return [
            BlacklistEntry(
                id=int(row["id"]),
                user_id=int(row["user_id"]),
                model_key=str(row["model_key"]) if row["model_key"] else None,
                seller_key=str(row["seller_key"]) if row["seller_key"] else None,
                comment=str(row["comment"] or ""),
                created_at=from_unix(row["created_at"]) or utcnow(),
            )
            for row in rows
        ]

    async def is_blacklisted(
        self, user_id: int, model_key: str | None, seller_key: str | None
    ) -> bool:
        rows = await self._fetchall(
            "SELECT model_key, seller_key FROM blacklist WHERE user_id = ?", (user_id,)
        )
        for row in rows:
            bl_model = row["model_key"]
            bl_seller = row["seller_key"]
            if bl_model and model_key and str(bl_model).lower() == model_key.lower():
                return True
            if bl_seller and seller_key and str(bl_seller).lower() == seller_key.lower():
                return True
        return False

    async def delete_blacklist(self, user_id: int, entry_id: int) -> bool:
        async with self._lock:
            conn = self.connection
            cur = await conn.execute(
                "DELETE FROM blacklist WHERE id = ? AND user_id = ?", (entry_id, user_id)
            )
            await conn.commit()
            deleted = cur.rowcount or 0
            await cur.close()
        return deleted > 0

    # ------------------------------------------------------------------ #
    #                          search stats                              #
    # ------------------------------------------------------------------ #
    async def record_run(
        self,
        search_id: int,
        *,
        found: int,
        error: str | None = None,
        captcha: bool = False,
    ) -> None:
        now = to_unix(utcnow()) or 0
        async with self._lock:
            conn = self.connection
            await conn.execute(
                "INSERT OR IGNORE INTO search_stats(search_id) VALUES(?)", (search_id,)
            )
            await conn.execute(
                """
                UPDATE search_stats SET
                    last_run_at = ?,
                    last_success_at = CASE WHEN ? IS NULL THEN ? ELSE last_success_at END,
                    last_error = ?,
                    error_count = error_count + CASE WHEN ? IS NULL THEN 0 ELSE 1 END,
                    captcha_count = captcha_count + ?,
                    total_runs = total_runs + 1,
                    total_found = total_found + ?
                WHERE search_id = ?
                """,
                (now, error, now, error, error, int(captcha), found, search_id),
            )
            await conn.commit()

    async def worker_stats(self) -> WorkerStats:
        stats = WorkerStats()
        total_row = await self._fetchone(
            """
            SELECT
                MAX(last_run_at) AS lr,
                MAX(last_success_at) AS ls,
                SUM(error_count) AS ec,
                SUM(captcha_count) AS cc,
                SUM(total_runs) AS tr,
                SUM(total_found) AS tf
            FROM search_stats
            """
        )
        if total_row:
            stats.last_run_at = from_unix(total_row["lr"])
            stats.last_success_at = from_unix(total_row["ls"])
            stats.error_count = int(total_row["ec"] or 0)
            stats.captcha_count = int(total_row["cc"] or 0)
            stats.total_runs = int(total_row["tr"] or 0)
            stats.total_found = int(total_row["tf"] or 0)
        last_error_row = await self._fetchone(
            "SELECT last_error FROM search_stats WHERE last_error IS NOT NULL "
            "ORDER BY last_run_at DESC LIMIT 1"
        )
        if last_error_row:
            stats.last_error = str(last_error_row["last_error"])
        counts = await self._fetchone(
            """
            SELECT
                (SELECT COUNT(*) FROM searches WHERE is_active = 1) AS active,
                (SELECT COUNT(*) FROM searches) AS total,
                (SELECT COUNT(*) FROM seen_items) AS seen,
                (SELECT COUNT(*) FROM blacklist) AS bl,
                (SELECT COUNT(*) FROM user_settings) AS users
            """
        )
        if counts:
            stats.active_searches = int(counts["active"] or 0)
            stats.total_searches = int(counts["total"] or 0)
            stats.seen_items = int(counts["seen"] or 0)
            stats.blacklist_entries = int(counts["bl"] or 0)
            stats.users = int(counts["users"] or 0)
        rows = await self._fetchall(
            """
            SELECT s.id, s.title, s.is_active, st.last_run_at, st.last_success_at,
                   st.error_count, st.captcha_count, st.total_found
            FROM searches s LEFT JOIN search_stats st ON st.search_id = s.id
            ORDER BY s.id DESC LIMIT 20
            """
        )
        stats.per_search = [
            {
                "id": int(row["id"]),
                "title": str(row["title"]),
                "is_active": bool(row["is_active"]),
                "last_run_at": from_unix(row["last_run_at"]),
                "last_success_at": from_unix(row["last_success_at"]),
                "error_count": int(row["error_count"] or 0),
                "captcha_count": int(row["captcha_count"] or 0),
                "total_found": int(row["total_found"] or 0),
            }
            for row in rows
        ]
        return stats

    # ------------------------------------------------------------------ #
    #                           known chats                              #
    # ------------------------------------------------------------------ #
    async def remember_chat(self, chat_id: int, title: str, chat_type: str) -> None:
        await self._execute(
            """
            INSERT INTO known_chats(chat_id, title, chat_type, added_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                title = excluded.title,
                chat_type = excluded.chat_type
            """,
            (chat_id, title, chat_type, to_unix(utcnow())),
        )

    async def list_known_chats(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = await self._fetchall(
            "SELECT * FROM known_chats ORDER BY added_at DESC LIMIT ?", (limit,)
        )
        return [
            {
                "chat_id": int(row["chat_id"]),
                "title": str(row["title"] or ""),
                "chat_type": str(row["chat_type"] or ""),
            }
            for row in rows
        ]

    # ------------------------------------------------------------------ #
    #                         housekeeping                               #
    # ------------------------------------------------------------------ #
    async def purge_old_seen_items(self, days: int) -> int:
        threshold = int(utcnow().timestamp()) - days * 86_400
        async with self._lock:
            conn = self.connection
            cur = await conn.execute("DELETE FROM seen_items WHERE updated_at < ?", (threshold,))
            await conn.commit()
            deleted = cur.rowcount or 0
            await cur.close()
        if deleted:
            log.info("db.seen.purged count=%s days=%s", deleted, days)
        return deleted

    async def vacuum(self) -> None:
        async with self._lock:
            await self.connection.execute("VACUUM")
            await self.connection.commit()


async def open_database(path: str | Path) -> Database:
    """Создаёт и инициализирует БД одним вызовом."""

    db = Database(path)
    await db.connect()
    return db
