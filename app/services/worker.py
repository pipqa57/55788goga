"""Фоновый планировщик: конкурентный обход поисков + очередь уведомлений.

Архитектура:

    Worker.start()
      ├── _scheduler_loop()   — раз в worker_idle_sleep ищет «просроченные» поиски
      │      и запускает _run_search() под asyncio.Semaphore(max_concurrent)
      └── _notify_loop()      — выгребает очередь NotificationJob и отправляет

Защита от дублей: ``self._running: set[int]`` — один поиск не может
выполняться параллельно сам с собой (ручной прогон из бота тоже проходит
через :meth:`Worker.run_search_now`, который проверяет это же множество).
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, TypedDict

from app.config import Settings
from app.models import (
    AvitoItem,
    DealEvaluation,
    SearchRunResult,
    SearchTask,
    UserSettings,
    utcnow,
)
from app.services.avito_client import AvitoBlockedError, AvitoClient, AvitoError
from app.services.deal_analyzer import AnalyzerContext, DealAnalyzer, rank_deals
from app.services.notifier import TelegramNotifier, build_initial_summary
from app.storage.db import Database, WorkerStats
from app.utils.logging import get_logger

log = get_logger(__name__)


class ClientStats(TypedDict):
    """Счётчики Avito-клиента для экрана статуса."""

    requests_total: int
    requests_failed: int
    captcha_total: int
    proxies: list[dict[str, Any]]


class WorkerDiagnostics(TypedDict):
    """Структура, которую возвращает :meth:`Worker.stats`."""

    running: bool
    started_at: datetime | None
    cycles: int
    queue_size: int
    notified_total: int
    active_searches: int
    scheduled: dict[int, datetime]
    db: WorkerStats
    client: ClientStats


#: Через сколько секунд повторять поиск, если он упал из-за блокировки/капчи.
BACKOFF_AFTER_ERROR_SEC: int = 120


@dataclass(slots=True)
class NotificationJob:
    """Элемент очереди на отправку в Telegram."""

    chat_id: int
    search: SearchTask
    evaluation: DealEvaluation
    attempts: int = 0
    created_at: datetime = field(default_factory=utcnow)


@dataclass(slots=True)
class _Workspace:
    """Снимок пользовательских настроек, собранный один раз на прогон."""

    settings: UserSettings
    rules: dict[str, int]
    blacklist_models: frozenset[str]
    blacklist_sellers: frozenset[str]


class Worker:
    """Планировщик обхода Avito и отправки уведомлений."""

    def __init__(
        self,
        db: Database,
        client: AvitoClient,
        notifier: TelegramNotifier,
        settings: Settings,
    ) -> None:
        self.db = db
        self.client = client
        self.notifier = notifier
        self.settings = settings

        self._search_semaphore = asyncio.Semaphore(settings.worker_max_concurrent_searches)
        self._notification_queue: asyncio.Queue[NotificationJob] = asyncio.Queue(maxsize=500)
        self._running: set[int] = set()
        self._running_lock = asyncio.Lock()
        self._next_run_at: dict[int, datetime] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._stop_event = asyncio.Event()
        self._started_at: datetime | None = None
        self._cycles: int = 0
        self._notified_total: int = 0
        self._queue_workers: int = max(1, settings.worker_max_concurrent_notifications)
        #: Колбэк «найти пользователя для нового поиска» не нужен: user_id берём из задачи.

    # ------------------------------------------------------------------ #
    #                            lifecycle                               #
    # ------------------------------------------------------------------ #
    @property
    def is_running(self) -> bool:
        return bool(self._tasks) and all(not task.done() for task in self._tasks)

    @property
    def started_at(self) -> datetime | None:
        return self._started_at

    async def start(self) -> None:
        if self._tasks:
            log.warning("worker.start.skipped reason=already_started")
            return
        self._stop_event.clear()
        self._started_at = utcnow()
        for search in await self.db.list_active_searches():
            if search.id is not None:
                # Небольшой разброс, чтобы не бить Avito пачкой сразу после рестарта.
                self._next_run_at.setdefault(search.id, self._started_at)
        self._tasks.append(asyncio.create_task(self._scheduler_loop(), name="worker.scheduler"))
        for index in range(self._queue_workers):
            self._tasks.append(
                asyncio.create_task(self._notify_loop(index), name=f"worker.notifier.{index}")
            )
        log.info(
            "worker.started searches=%s concurrency=%s notifier_workers=%s",
            len(self._next_run_at),
            self.settings.worker_max_concurrent_searches,
            self._queue_workers,
        )

    async def stop(self) -> None:
        """Graceful shutdown: останавливаем циклы и ждём текущие прогоны."""

        self._stop_event.set()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks.clear()
        # Дренируем очередь уведомлений (не более 10 секунд).
        deadline = time.monotonic() + 10
        while not self._notification_queue.empty() and time.monotonic() < deadline:
            try:
                job = self._notification_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            with contextlib.suppress(Exception):
                await self._deliver(job)
            self._notification_queue.task_done()
        log.info(
            "worker.stopped cycles=%s notified=%s queue=%s",
            self._cycles,
            self._notified_total,
            self._notification_queue.qsize(),
        )

    # ------------------------------------------------------------------ #
    #                          scheduler loop                            #
    # ------------------------------------------------------------------ #
    async def _scheduler_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self._scheduler_tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - цикл не должен умирать
                log.exception("worker.scheduler.error error=%s", exc)
            self._cycles += 1
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(), timeout=self.settings.worker_idle_sleep
                )
            except TimeoutError:
                continue

    async def _scheduler_tick(self) -> None:
        now = utcnow()
        searches = await self.db.list_active_searches()
        active_ids = {search.id for search in searches if search.id is not None}
        for stale_id in set(self._next_run_at) - active_ids:
            self._next_run_at.pop(stale_id, None)

        due: list[SearchTask] = []
        for search in searches:
            if search.id is None:
                continue
            next_at = self._next_run_at.get(search.id)
            if next_at is None:
                next_at = now
                self._next_run_at[search.id] = next_at
            if next_at <= now:
                due.append(search)

        for search in due:
            asyncio.create_task(self._launch(search), name=f"worker.search.{search.id}")

    async def _launch(self, search: SearchTask) -> None:
        """Запускает прогон поиска, соблюдая лимит конкурентности."""

        search_id = search.id
        if search_id is None:
            return
        async with self._search_semaphore:
            if not await self._acquire_slot(search_id):
                log.debug("worker.skip.already_running search_id=%s", search_id)
                return
            try:
                result = await self._run_search(search, notify=True)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.exception("worker.search.failed search_id=%s error=%s", search_id, exc)
                result = SearchRunResult(
                    search_id=search_id, user_id=search.user_id, errors=1
                ).finish()
            finally:
                await self._release_slot(search_id)
            await self._schedule_next(search, result)

    async def _schedule_next(self, search: SearchTask, result: SearchRunResult) -> None:
        if search.id is None:
            return
        if not search.is_active:
            self._next_run_at.pop(search.id, None)
            return
        user_settings = await self.db.get_user_settings(
            search.user_id, self.settings.default_check_interval
        )
        interval = max(30, user_settings.check_interval_sec)
        if result.errors and not result.fetched:
            interval = max(interval, BACKOFF_AFTER_ERROR_SEC)
        self._next_run_at[search.id] = utcnow() + timedelta(seconds=interval)
        log.debug(
            "worker.next_run search_id=%s in=%ss errors=%s", search.id, interval, result.errors
        )

    # ------------------------------------------------------------------ #
    #                         running slots                               #
    # ------------------------------------------------------------------ #
    async def _acquire_slot(self, search_id: int) -> bool:
        async with self._running_lock:
            if search_id in self._running:
                return False
            self._running.add(search_id)
            return True

    async def _release_slot(self, search_id: int) -> None:
        async with self._running_lock:
            self._running.discard(search_id)

    def is_search_running(self, search_id: int) -> bool:
        return search_id in self._running

    # ------------------------------------------------------------------ #
    #                           public API                               #
    # ------------------------------------------------------------------ #
    async def run_search_now(
        self, search: SearchTask, *, notify: bool = True, force_initial: bool = False
    ) -> SearchRunResult:
        """Ручной прогон (кнопка «Прогнать поиск сейчас»)."""

        search_id = search.id
        if search_id is None:
            raise ValueError("search must be persisted")
        if not await self._acquire_slot(search_id):
            raise RuntimeError("Поиск уже выполняется, подождите пару секунд")
        try:
            if force_initial:
                await self.db.update_search(search_id, is_initialized=False)
                search = await self.db.get_search(search_id) or search
            result = await self._run_search(search, notify=notify)
        finally:
            await self._release_slot(search_id)
        await self._schedule_next(search, result)
        return result

    async def send_initial_preview(self, search: SearchTask, limit: int = 3) -> int:
        """Принудительно присылает лучшие объявления даже для «инициализированного» поиска."""

        if search.id is None:
            return 0
        page = await self.client.search(search.url, limit=self.settings.max_items_per_search)
        workspace = await self._workspace(search.user_id)
        analyzer = self._build_analyzer(workspace)
        evaluations = analyzer.evaluate_many(page.items, search, {}, initial_run=True)
        deals = rank_deals(evaluations)[:limit]
        for evaluation in deals:
            await self._enqueue(search, evaluation)
        await self.db.upsert_seen_items(page.items, search.id)
        return len(deals)

    # ------------------------------------------------------------------ #
    #                         core run logic                             #
    # ------------------------------------------------------------------ #
    async def _workspace(self, user_id: int) -> _Workspace:
        settings = await self.db.get_user_settings(user_id, self.settings.default_check_interval)
        rules_models = await self.db.list_model_rules(user_id)
        blacklist = await self.db.list_blacklist(user_id)
        return _Workspace(
            settings=settings,
            rules={rule.model_key: rule.max_price for rule in rules_models},
            blacklist_models=frozenset(
                entry.model_key.lower() for entry in blacklist if entry.model_key
            ),
            blacklist_sellers=frozenset(
                entry.seller_key.lower() for entry in blacklist if entry.seller_key
            ),
        )

    def _build_analyzer(self, workspace: _Workspace) -> DealAnalyzer:
        context = AnalyzerContext.from_settings(
            workspace.settings,
            rules=workspace.rules,
            blacklist_models=workspace.blacklist_models,
            blacklist_sellers=workspace.blacklist_sellers,
            price_drop_threshold_pct=self.settings.price_drop_threshold_pct,
        )
        return DealAnalyzer(context)

    async def _run_search(self, search: SearchTask, *, notify: bool) -> SearchRunResult:
        """Один полный прогон поиска: fetch -> parse -> analyze -> queue."""

        if search.id is None:
            raise ValueError("search must be persisted")

        result = SearchRunResult(search_id=search.id, user_id=search.user_id)
        workspace = await self._workspace(search.user_id)
        analyzer = self._build_analyzer(workspace)
        initial_run = not search.is_initialized

        page = None
        captcha = False
        error_text: str | None = None
        try:
            page = await self.client.search(search.url, limit=self.settings.max_items_per_search)
            result.fetched = len(page.items)
        except AvitoBlockedError as exc:
            captcha = True
            error_text = str(exc)
            result.errors += 1
            log.warning("worker.blocked search_id=%s error=%s", search.id, exc)
        except AvitoError as exc:
            error_text = str(exc)
            result.errors += 1
            log.error("worker.avito_error search_id=%s error=%s", search.id, exc)
        except Exception as exc:  # noqa: BLE001 - прогон не должен валить воркер
            error_text = f"{type(exc).__name__}: {exc}"
            result.errors += 1
            log.exception("worker.unexpected_error search_id=%s", search.id)

        result.captcha = captcha

        if page is None:
            await self.db.record_run(search.id, found=0, error=error_text, captcha=captcha)
            return result.finish()

        items = [item for item in page.items if item.item_id]
        seen_prices = await self.db.get_seen_prices(search.id)
        evaluations = analyzer.evaluate_many(items, search, seen_prices, initial_run=initial_run)
        result.fresh = sum(1 for evaluation in evaluations if evaluation.is_new)
        deals = rank_deals(evaluations)
        result.deals = len(deals)

        if initial_run:
            # Первый прогон: сохраняем всё, присылаем 1–3 лучших и ставим флаг
            # инициализации ВСЕГДА, иначе каждый следующий прогон снова «первый».
            result.notified = await self._handle_initial_run(search, deals, items, notify)
            await self.db.update_search(search.id, is_initialized=True)
        else:
            for evaluation in deals:
                if self._should_notify(evaluation, workspace):
                    await self._enqueue(search, evaluation)
                    result.notified += 1

        # Все просмотренные объявления фиксируем (цены обновляются).
        await self.db.upsert_seen_items(items, search.id)
        await self.db.record_run(search.id, found=len(items), error=error_text, captcha=captcha)
        result.finish()
        log.info(
            "worker.run.done search_id=%s fetched=%s fresh=%s deals=%s notified=%s captcha=%s duration=%.1fs",
            search.id,
            result.fetched,
            result.fresh,
            result.deals,
            result.notified,
            result.captcha,
            result.duration_sec,
        )
        return result

    async def _handle_initial_run(
        self,
        search: SearchTask,
        deals: list[DealEvaluation],
        items: Sequence[AvitoItem],
        notify: bool,
    ) -> int:
        """Первый прогон: сохраняем всё и присылаем 1–3 лучших как тест.

        Один из слотов бюджета ``notify_initial_items`` занимает сводка,
        поэтому карточек уходит максимум ``notify_initial_items - 1``.
        """

        if not notify:
            return 0
        limit = max(0, self.settings.notify_initial_items)
        if limit <= 0:
            return 0
        scanned = len(items)
        chat_id = search.notify_chat_id
        preview = deals[: max(0, limit - 1)]

        summary = build_initial_summary(search, preview, scanned)
        delivered = await self.notifier.send_text(chat_id, summary)
        sent = 1 if delivered.ok else 0
        for evaluation in preview:
            await self._enqueue(search, evaluation)
            sent += 1
        return sent

    @staticmethod
    def _should_notify(evaluation: DealEvaluation, workspace: _Workspace) -> bool:
        """Финальные проверки перед отправкой.

        Если пользователь выключил «уведомлять о падении цены», то новые
        объявления всё равно присылаются, а падения цены — нет.
        """

        if workspace.settings.notify_price_drop:
            return True
        return evaluation.previous_price is None

    # ------------------------------------------------------------------ #
    #                         notification queue                         #
    # ------------------------------------------------------------------ #
    async def _enqueue(self, search: SearchTask, evaluation: DealEvaluation) -> None:
        job = NotificationJob(chat_id=search.notify_chat_id, search=search, evaluation=evaluation)
        try:
            self._notification_queue.put_nowait(job)
        except asyncio.QueueFull:
            log.error(
                "worker.queue_full search_id=%s item=%s — ждём освобождения места",
                search.id,
                evaluation.item.item_id,
            )
            await self._notification_queue.put(job)

    async def _notify_loop(self, index: int) -> None:
        while not self._stop_event.is_set():
            try:
                job = await asyncio.wait_for(self._notification_queue.get(), timeout=5.0)
            except TimeoutError:
                continue
            except asyncio.CancelledError:
                raise
            try:
                await self._deliver(job)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.exception("worker.notify_worker_error index=%s error=%s", index, exc)
            finally:
                self._notification_queue.task_done()

    async def _deliver(self, job: NotificationJob) -> bool:
        job.attempts += 1
        result = await self.notifier.send_item(job.chat_id, job.evaluation, job.search)
        if result.ok:
            self._notified_total += 1
            return True

        if result.migrated_chat_id is not None and job.search.id is not None:
            log.warning(
                "worker.chat_migrated search_id=%s new_chat=%s",
                job.search.id,
                result.migrated_chat_id,
            )
            await self.db.update_search(job.search.id, target_chat_id=result.migrated_chat_id)
            job.chat_id = result.migrated_chat_id
            if job.attempts < 2:
                return await self._deliver(job)
            return False

        if result.error == "forbidden" and job.search.id is not None:
            log.error(
                "worker.bot_forbidden search_id=%s chat_id=%s — привязка снята",
                job.search.id,
                job.chat_id,
            )
            if job.search.target_chat_id is not None:
                await self.db.update_search(job.search.id, target_chat_id=None)
            return False

        if job.attempts < 3:
            delay = 2.0 * job.attempts
            log.info(
                "worker.notify_retry item=%s attempt=%s delay=%.1fs",
                job.evaluation.item.item_id,
                job.attempts,
                delay,
            )
            await asyncio.sleep(delay)
            return await self._deliver(job)
        log.error(
            "worker.notify_failed item=%s attempts=%s error=%s",
            job.evaluation.item.item_id,
            job.attempts,
            result.error,
        )
        return False

    # ------------------------------------------------------------------ #
    #                            diagnostics                             #
    # ------------------------------------------------------------------ #
    async def stats(self) -> WorkerDiagnostics:
        db_stats = await self.db.worker_stats()
        client_stats: ClientStats = {
            "requests_total": self.client.requests_total,
            "requests_failed": self.client.requests_failed,
            "captcha_total": self.client.captcha_total,
            "proxies": self.client.proxy_pool.snapshot(),
        }
        return {
            "running": self.is_running,
            "started_at": self._started_at,
            "cycles": self._cycles,
            "queue_size": self._notification_queue.qsize(),
            "notified_total": self._notified_total,
            "active_searches": len(self._running),
            "scheduled": dict(self._next_run_at),
            "db": db_stats,
            "client": client_stats,
        }

    def next_run_at(self, search_id: int) -> datetime | None:
        return self._next_run_at.get(search_id)

    async def force_reschedule(self, search_id: int, delay_sec: int = 0) -> None:
        self._next_run_at[search_id] = utcnow() + timedelta(seconds=max(0, delay_sec))

    async def drop_search(self, search_id: int) -> None:
        self._next_run_at.pop(search_id, None)


def describe_interval(seconds: int) -> str:
    """180 -> «3 мин», 30 -> «30 сек», 3600 -> «1 ч»."""

    if seconds < 60:
        return f"{seconds} сек"
    if seconds < 3600:
        minutes = seconds / 60
        return f"{minutes:.0f} мин" if minutes >= 1 else f"{seconds} сек"
    hours = seconds / 3600
    return f"{hours:.1f} ч".replace(".0", "")


class NullNotifier:
    """Заглушка-нотификатор для тестов (не отправляет ничего в сеть).

    Не заглушка-production: используется только в unit-тестах воркера.
    """

    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    async def send_item(self, chat_id: int, evaluation: DealEvaluation, search: SearchTask) -> Any:
        from app.services.notifier import NotificationResult

        self.sent.append((chat_id, evaluation.item.item_id))
        return NotificationResult(ok=True, message_id=1)

    async def send_text(self, chat_id: int, text: str, keyboard: Any = None) -> Any:
        from app.services.notifier import NotificationResult

        self.sent.append((chat_id, text))
        return NotificationResult(ok=True, message_id=1)


async def run_once(worker: Worker, searches: Iterable[SearchTask]) -> list[SearchRunResult]:
    """Утилита для CLI/тестов: прогнать набор поисков последовательно."""

    results: list[SearchRunResult] = []
    for search in searches:
        results.append(await worker.run_search_now(search, notify=False))
    return results


NotifyHook = Callable[[NotificationJob], Awaitable[bool]]
