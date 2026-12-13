"""Слой хранения данных (SQLite/aiosqlite)."""

from __future__ import annotations

from app.storage.db import DEFAULT_STOP_WORDS, SCHEMA_VERSION, Database, WorkerStats, open_database

__all__ = [
    "DEFAULT_STOP_WORDS",
    "SCHEMA_VERSION",
    "Database",
    "WorkerStats",
    "open_database",
]
