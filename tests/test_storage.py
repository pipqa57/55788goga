"""Тесты слоя SQLite: миграции, CRUD, дедупликация, статистика."""

from __future__ import annotations

import pytest
from app.models import SearchTask, UserSettings
from app.storage.db import DEFAULT_STOP_WORDS, Database


@pytest.mark.asyncio()
async def test_migration_creates_tables(db: Database) -> None:
    rows = await db._fetchall("SELECT name FROM sqlite_master WHERE type='table'")
    names = {row["name"] for row in rows}
    for table in (
        "searches",
        "model_rules",
        "seen_items",
        "user_settings",
        "blacklist",
        "search_stats",
        "known_chats",
        "schema_migrations",
    ):
        assert table in names

    journal = await db._fetchone("PRAGMA journal_mode")
    assert str(journal[0]).lower() == "wal"


@pytest.mark.asyncio()
async def test_search_crud(db: Database, search_task: SearchTask) -> None:
    search_id = await db.add_search(search_task)
    loaded = await db.get_search(search_id)
    assert loaded is not None
    assert loaded.title == search_task.title
    assert loaded.url.endswith("s=104")
    assert loaded.is_active is True

    await db.update_search(search_id, max_price=35000, only_private=True)
    updated = await db.get_search(search_id)
    assert updated is not None
    assert updated.max_price == 35000
    assert updated.only_private is True

    await db.set_search_active(search_id, False)
    assert len(await db.list_active_searches()) == 0

    await db.delete_search(search_id)
    assert await db.get_search(search_id) is None


@pytest.mark.asyncio()
async def test_model_rules_upsert(db: Database) -> None:
    await db.upsert_model_rule(1, "iphone 13 128", 38000)
    await db.upsert_model_rule(1, "iphone 13 128", 35000)
    rules = await db.list_model_rules(1)
    assert len(rules) == 1
    assert rules[0].max_price == 35000
    assert await db.delete_model_rule(1, rules[0].id or 0) is True
    assert await db.list_model_rules(1) == []


@pytest.mark.asyncio()
async def test_seen_items_dedup_and_price_update(
    db: Database, search_task: SearchTask, make_item: object
) -> None:
    search_id = await db.add_search(search_task)
    item = make_item(price=40000)  # type: ignore[operator]
    await db.upsert_seen_items([item], search_id)
    assert await db.get_seen_price(item.item_id, search_id) == 40000

    cheaper = make_item(price=36000)  # type: ignore[operator]
    await db.upsert_seen_items([cheaper], search_id)
    assert await db.get_seen_price(item.item_id, search_id) == 36000
    assert await db.count_seen_items(search_id) == 1


@pytest.mark.asyncio()
async def test_user_settings_defaults_and_update(db: Database) -> None:
    settings = await db.get_user_settings(99, default_interval=180)
    assert settings.user_id == 99
    assert settings.check_interval_sec == 180
    assert set(DEFAULT_STOP_WORDS).issubset(set(settings.stop_words))

    settings.stop_words = ["битый"]
    settings.notify_price_drop = False
    settings.proxy_pool = ["http://1.2.3.4:8080"]
    settings.min_rating = 4.5
    await db.save_user_settings(settings)

    reloaded = await db.get_user_settings(99)
    assert reloaded.stop_words == ["битый"]
    assert reloaded.notify_price_drop is False
    assert reloaded.proxy_pool == ["http://1.2.3.4:8080"]
    assert reloaded.min_rating == 4.5


@pytest.mark.asyncio()
async def test_blacklist(db: Database) -> None:
    await db.add_blacklist(5, model_key="iphone 13 128")
    await db.add_blacklist(5, seller_key="seller-1")
    entries = await db.list_blacklist(5)
    assert len(entries) == 2
    assert await db.is_blacklisted(5, "iphone 13 128", None) is True
    assert await db.is_blacklisted(5, None, "seller-1") is True
    assert await db.is_blacklisted(5, "iphone 15 128", None) is False
    assert await db.delete_blacklist(5, entries[0].id) is True


@pytest.mark.asyncio()
async def test_search_stats(db: Database, search_task: SearchTask) -> None:
    search_id = await db.add_search(search_task)
    await db.record_run(search_id, found=10)
    await db.record_run(search_id, found=0, error="HTTP 403", captcha=True)
    stats = await db.worker_stats()
    assert stats.total_runs == 2
    assert stats.error_count == 1
    assert stats.captcha_count == 1
    assert stats.last_error == "HTTP 403"
    assert stats.active_searches == 1
    assert stats.per_search[0]["id"] == search_id


@pytest.mark.asyncio()
async def test_known_chats(db: Database) -> None:
    await db.remember_chat(-1001234567890, "Test channel", "channel")
    await db.remember_chat(-1001234567890, "Test channel renamed", "channel")
    chats = await db.list_known_chats()
    assert len(chats) == 1
    assert chats[0]["title"] == "Test channel renamed"


@pytest.mark.asyncio()
async def test_transaction_rollback(db: Database) -> None:
    with pytest.raises(RuntimeError):
        async with db.transaction() as conn:
            await conn.execute(
                "INSERT INTO known_chats(chat_id, title, chat_type, added_at) VALUES(1, 'x', 'y', 0)"
            )
            raise RuntimeError("boom")
    assert await db.list_known_chats() == []


def test_user_settings_model_defaults() -> None:
    settings = UserSettings(user_id=1)
    assert settings.notify_price_drop is True
    assert settings.stop_words == []
