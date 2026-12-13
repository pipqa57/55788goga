"""Точка входа: инициализация БД, бота, воркера и graceful shutdown.

Запуск::

    python -m app.main

Переменные окружения читаются из ``.env`` (см. ``.env.example``).
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import sys
from types import FrameType
from typing import Final

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from app.bot.context import BotContext
from app.bot.filters import AccessFilter
from app.bot.handlers import build_root_router
from app.bot.middlewares import AccessMiddleware, ErrorMiddleware
from app.config import Settings, get_settings
from app.services.avito_client import AvitoClient
from app.services.notifier import TelegramNotifier
from app.services.worker import Worker
from app.storage.db import Database
from app.utils.logging import get_logger, setup_logging

log = get_logger(__name__)

STOP_SIGNALS: Final[tuple[signal.Signals, ...]] = (signal.SIGINT, signal.SIGTERM)


class Application:
    """Контейнер зависимостей + жизненный цикл."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db: Database | None = None
        self.bot: Bot | None = None
        self.avito: AvitoClient | None = None
        self.notifier: TelegramNotifier | None = None
        self.worker: Worker | None = None
        self.dispatcher: Dispatcher | None = None
        self._stop_event = asyncio.Event()

    # ------------------------------------------------------------------ #
    def request_stop(self) -> None:
        if not self._stop_event.is_set():
            log.info("app.stop_requested")
            self._stop_event.set()

    # ------------------------------------------------------------------ #
    async def setup(self) -> None:
        settings = self.settings
        settings.ensure_directories()

        self.db = Database(settings.db_path)
        await self.db.connect()

        self.avito = AvitoClient(settings)
        self.bot = Bot(
            token=settings.token,
            session=AiohttpSession(),
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        self.notifier = TelegramNotifier(
            self.bot, concurrency=settings.worker_max_concurrent_notifications
        )
        self.worker = Worker(self.db, self.avito, self.notifier, settings)

        dispatcher = Dispatcher(storage=MemoryStorage())
        ctx = BotContext(
            settings=settings,
            db=self.db,
            worker=self.worker,
            avito=self.avito,
            notifier=self.notifier,
            bot=self.bot,
        )
        access_filter = AccessFilter(settings)
        for observer in (
            dispatcher.message,
            dispatcher.callback_query,
            dispatcher.edited_message,
        ):
            observer.filter(access_filter)
            observer.outer_middleware(ErrorMiddleware())

        dispatcher.message.outer_middleware(AccessMiddleware(settings))
        dispatcher.callback_query.outer_middleware(AccessMiddleware(settings))
        dispatcher.include_router(build_root_router(ctx))
        self.dispatcher = dispatcher

        me = await self.bot.get_me()
        log.info("bot.authorized username=@%s id=%s", me.username, me.id)

    # ------------------------------------------------------------------ #
    async def run(self) -> None:
        if self.dispatcher is None or self.worker is None or self.bot is None:
            raise RuntimeError("Application.setup() must be called before run()")

        await self.worker.start()
        await self._notify_startup()

        loop = asyncio.get_running_loop()
        for sig in STOP_SIGNALS:
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, self.request_stop)

        stop_task = asyncio.create_task(self._stop_event.wait(), name="app.stop_watcher")
        polling_task = asyncio.create_task(
            self.dispatcher.start_polling(
                self.bot,
                allowed_updates=self.dispatcher.resolve_used_update_types(),
                handle_signals=False,
                close_bot_session=False,
            ),
            name="app.polling",
        )

        done, pending = await asyncio.wait(
            {stop_task, polling_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        for task in done:
            exc = task.exception()
            if exc is not None:
                log.error("app.task_failed task=%s error=%s", task.get_name(), exc)

    async def _notify_startup(self) -> None:
        if self.bot is None or self.worker is None:
            return
        for admin_id in self.settings.admin_ids:
            await self.notifier.send_text(  # type: ignore[union-attr]
                admin_id,
                "✅ <b>Бот запущен</b>\n\n"
                f"Интервал по умолчанию: {self.settings.default_check_interval} сек\n"
                f"БД: <code>{self.settings.db_path}</code>\n"
                "Открой /start, чтобы управлять поисками.",
            )

    # ------------------------------------------------------------------ #
    async def shutdown(self) -> None:
        log.info("app.shutdown.start")
        if self.worker is not None:
            with contextlib.suppress(Exception):
                await self.worker.stop()
        if self.avito is not None:
            with contextlib.suppress(Exception):
                await self.avito.close()
        if self.bot is not None:
            with contextlib.suppress(Exception):
                await self.bot.session.close()
        if self.db is not None:
            with contextlib.suppress(Exception):
                await self.db.close()
        log.info("app.shutdown.done")


async def amain() -> int:
    try:
        settings = get_settings()
    except Exception as exc:  # noqa: BLE001 - конфиг может быть невалиден
        setup_logging(level="INFO", log_file=None)
        log.critical("config.invalid error=%s", exc)
        print(f"❌ Ошибка конфигурации: {exc}", file=sys.stderr)
        return 2

    setup_logging(level=settings.log_level, log_file=settings.log_file)
    log.info(
        "app.start admin_ids=%s interval=%s db=%s proxies=%s",
        settings.admin_ids or "all",
        settings.default_check_interval,
        settings.db_path,
        len(settings.proxy_list),
    )

    app = Application(settings)
    exit_code = 0
    try:
        await app.setup()
        await app.run()
    except asyncio.CancelledError:
        log.info("app.cancelled")
    except Exception as exc:  # noqa: BLE001
        log.exception("app.fatal error=%s", exc)
        exit_code = 1
    finally:
        await app.shutdown()
    return exit_code


def main() -> None:
    """Синхронная обёртка для ``python -m app.main``."""

    try:
        code = asyncio.run(amain())
    except KeyboardInterrupt:
        print("\nОстановлено пользователем", file=sys.stderr)
        code = 0
    sys.exit(code)


def _handle_signal(signum: int, frame: FrameType | None) -> None:
    """Fallback-обработчик, если ``loop.add_signal_handler`` недоступен (Windows)."""

    raise KeyboardInterrupt


if __name__ == "__main__":
    main()
