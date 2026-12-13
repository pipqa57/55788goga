"""Тесты воркера: первый прогон, дедупликация, очередь уведомлений."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import pytest
import pytest_asyncio
from app.config import Settings
from app.models import AvitoItem, ParsedPage, SearchRunResult, SearchTask, SellerType
from app.services.worker import Worker
from app.storage.db import Database


class _FakePool:
    """Минимальный двойник ProxyPool для воркера."""

    def snapshot(self) -> list[dict[str, Any]]:
        return []


@dataclass
class FakeAvito:
    """Подмена AvitoClient в тестах (без сети)."""

    pages: dict[str, ParsedPage] = field(default_factory=dict)
    error: Exception | None = None
    calls: int = 0
    requests_total: int = 0
    requests_failed: int = 0
    captcha_total: int = 0
    proxy_pool: Any = field(default_factory=_FakePool)

    async def search(self, url: str, *, limit: int = 50) -> ParsedPage:
        self.calls += 1
        self.requests_total += 1
        if self.error is not None:
            raise self.error
        page = self.pages.get(url)
        if page is None:
            return ParsedPage(url=url, items=[], source="html")
        return page


@dataclass
class FakeNotifier:
    sent: list[tuple[int, str]] = field(default_factory=list)

    async def send_item(self, chat_id: int, evaluation: Any, search: SearchTask) -> Any:
        from app.services.notifier import NotificationResult

        self.sent.append((chat_id, evaluation.item.item_id))
        return NotificationResult(ok=True, message_id=len(self.sent))

    async def send_text(self, chat_id: int, text: str, keyboard: Any = None) -> Any:
        from app.services.notifier import NotificationResult

        self.sent.append((chat_id, "text"))
        return NotificationResult(ok=True, message_id=len(self.sent))


def _item(
    item_id: str,
    price: int,
    title: str = "iPhone 13 128GB",
    description: str = "идеал",
) -> AvitoItem:
    return AvitoItem(
        item_id=item_id,
        title=title,
        price=price,
        description=description,
        seller_rating=4.9,
        reviews_count=100,
        seller_type=SellerType.PRIVATE,
        seller_id=f"seller-{item_id}",
        url=f"https://www.avito.ru/{item_id}",
    )


@pytest.fixture()
def fake_client() -> FakeAvito:
    return FakeAvito()


@pytest_asyncio.fixture()
async def worker(
    db: Database, settings: Settings, fake_client: FakeAvito
) -> AsyncIterator[tuple[Worker, FakeNotifier]]:
    notifier = FakeNotifier()
    instance = Worker(db, fake_client, notifier, settings)  # type: ignore[arg-type]
    yield instance, notifier


def _drain(worker_instance: Worker, notifier: FakeNotifier) -> None:
    """Достаёт задания из очереди и доставляет их (синхронная эмуляция _notify_loop)."""


@pytest.mark.asyncio()
async def test_initial_run_sends_only_preview(
    db: Database, settings: Settings, worker: tuple[Worker, FakeNotifier], fake_client: FakeAvito
) -> None:
    instance, notifier = worker
    task = SearchTask(
        user_id=1,
        title="Москва",
        url="https://www.avito.ru/moskva/telefony",
        max_price=40000,
    )
    search_id = await db.add_search(task)
    task.id = search_id
    fake_client.pages[task.url] = ParsedPage(
        url=task.url,
        items=[
            _item("1", 39000),
            _item("2", 20000),
            _item("3", 35000),
            _item("4", 37000),
            _item("5", 50000),
        ],
        source="html",
    )

    result = await instance.run_search_now(task, notify=True)
    assert isinstance(result, SearchRunResult)
    assert result.fetched == 5
    assert result.notified == settings.notify_initial_items
    # Сводка ушла сразу и заняла один слот бюджета, остальное — в очереди.
    assert len(notifier.sent) == 1
    assert instance._notification_queue.qsize() == settings.notify_initial_items - 1
    assert result.notified == settings.notify_initial_items
    assert len(notifier.sent) == 1  # только сводка, карточки ещё в очереди

    refreshed = await db.get_search(search_id)
    assert refreshed is not None and refreshed.is_initialized is True
    assert await db.count_seen_items(search_id) == 5


@pytest.mark.asyncio()
async def test_second_run_notifies_only_new_and_cheaper(
    db: Database, settings: Settings, worker: tuple[Worker, FakeNotifier], fake_client: FakeAvito
) -> None:
    instance, _notifier = worker
    task = SearchTask(
        user_id=1,
        title="Москва",
        url="https://www.avito.ru/moskva/telefony",
        max_price=40000,
    )
    search_id = await db.add_search(task)
    task.id = search_id

    fake_client.pages[task.url] = ParsedPage(
        url=task.url,
        items=[_item("1", 39000), _item("2", 38000)],
        source="html",
    )
    await instance.run_search_now(task, notify=False)
    await db.update_search(search_id, is_initialized=True)

    # Тот же набор + новинка + падение цены на 6%
    fake_client.pages[task.url] = ParsedPage(
        url=task.url,
        items=[_item("1", 36000), _item("2", 38000), _item("3", 31000)],
        source="html",
    )
    while not instance._notification_queue.empty():
        instance._notification_queue.get_nowait()

    task = await db.get_search(search_id)
    assert task is not None
    result = await instance.run_search_now(task, notify=True)
    assert result.deals >= 2
    assert instance._notification_queue.qsize() == result.notified

    queued: list[str] = []
    while not instance._notification_queue.empty():
        job = instance._notification_queue.get_nowait()
        queued.append(job.evaluation.item.item_id)
    assert "1" in queued  # цена упала на 7.7%
    assert "3" in queued  # новое объявление
    assert "2" not in queued  # без изменений и выше лимита? (38000 <= 40000, но цена не менялась)


@pytest.mark.asyncio()
async def test_avito_error_is_recorded(
    db: Database, worker: tuple[Worker, FakeNotifier], fake_client: FakeAvito
) -> None:
    instance, _notifier = worker
    task = SearchTask(user_id=1, title="Москва", url="https://www.avito.ru/moskva/telefony")
    search_id = await db.add_search(task)
    task.id = search_id
    fake_client.error = RuntimeError("boom")

    result = await instance.run_search_now(task, notify=False)
    assert result.errors == 1
    stats = await db.worker_stats()
    assert stats.error_count == 1
    assert stats.last_error is not None and "boom" in stats.last_error


@pytest.mark.asyncio()
async def test_worker_skip_parallel_run(worker: tuple[Worker, FakeNotifier]) -> None:
    instance, _notifier = worker
    acquired = await instance._acquire_slot(5)
    assert acquired is True
    assert await instance._acquire_slot(5) is False
    await instance._release_slot(5)
    assert instance.is_search_running(5) is False


@pytest.mark.asyncio()
async def test_stats_payload(worker: tuple[Worker, FakeNotifier], db: Database) -> None:
    instance, _notifier = worker
    task = SearchTask(user_id=1, title="Москва", url="https://www.avito.ru/moskva/telefony")
    await db.add_search(task)
    stats = await instance.stats()
    assert stats["running"] is False
    assert stats["queue_size"] == 0
    assert "db" in stats and "client" in stats


@pytest.mark.asyncio()
async def test_blacklist_prevents_notification(
    db: Database, worker: tuple[Worker, FakeNotifier], fake_client: FakeAvito
) -> None:
    instance, _notifier = worker
    task = SearchTask(
        user_id=1, title="Москва", url="https://www.avito.ru/moskva/telefony", max_price=40000
    )
    search_id = await db.add_search(task)
    task.id = search_id
    await db.add_blacklist(1, model_key="iphone 13 128")
    fake_client.pages[task.url] = ParsedPage(url=task.url, items=[_item("1", 20000)], source="html")

    result = await instance.run_search_now(task, notify=True)
    assert result.deals == 0
    assert instance._notification_queue.qsize() == 0
