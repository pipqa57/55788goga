"""Тесты сборки приложения: Application.setup/run/shutdown с фейковой сетью."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import app.main as main_module
import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.types import User
from app.config import Settings
from app.main import Application
from tests.test_handlers import MockedSession


class _SmokeSession(MockedSession):
    """Фейковая сессия: get_me отдают отдельно, остальное — запись вызовов."""


@pytest_asyncio.fixture()
async def application(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Application]:
    session = _SmokeSession()
    settings.admin_ids = [1001]

    def factory(*args: object, **kwargs: object) -> _SmokeSession:
        return session

    monkeypatch.setattr(main_module, "AiohttpSession", factory)

    async def fake_get_me(self: Bot) -> User:
        return User(id=777, is_bot=True, first_name="Bot", username="smoke_bot")

    monkeypatch.setattr(Bot, "get_me", fake_get_me)

    app = Application(settings)
    await app.setup()
    try:
        yield app
    finally:
        await app.shutdown()


@pytest.mark.asyncio()
async def test_setup_builds_dispatcher(application: Application) -> None:
    assert application.dispatcher is not None
    assert application.worker is not None
    assert application.avito is not None
    assert application.db is not None
    used = application.dispatcher.resolve_used_update_types()
    assert "message" in used and "callback_query" in used
    assert application.bot is not None


@pytest.mark.asyncio()
async def test_database_ready_after_setup(application: Application) -> None:
    assert application.db is not None
    rows = await application.db._fetchall("SELECT name FROM sqlite_master WHERE type='table'")
    assert any(row["name"] == "searches" for row in rows)


@pytest.mark.asyncio()
async def test_worker_lifecycle(application: Application) -> None:
    worker = application.worker
    assert worker is not None
    await worker.start()
    assert worker.is_running is True
    await asyncio.sleep(0.05)
    await worker.stop()
    assert worker.is_running is False


@pytest.mark.asyncio()
async def test_startup_notification_sent(application: Application) -> None:
    await application._notify_startup()
    session = application.bot.session if application.bot is not None else None
    assert isinstance(session, _SmokeSession)
    texts = session.texts()
    assert any("Бот запущен" in text for text in texts)


@pytest.mark.asyncio()
async def test_stop_event(application: Application) -> None:
    assert not application._stop_event.is_set()
    application.request_stop()
    assert application._stop_event.is_set()
    # Повторный вызов не должен падать.
    application.request_stop()
    assert application._stop_event.is_set()
