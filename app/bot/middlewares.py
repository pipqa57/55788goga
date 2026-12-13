"""Middleware: аккуратная обработка ошибок и запрет доступа по ADMIN_IDS."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, User

from app.bot import keyboards as kb
from app.bot import ui
from app.config import Settings
from app.utils.logging import get_logger

log = get_logger(__name__)


class AccessMiddleware(BaseMiddleware):
    """Отклоняет запросы пользователей вне ``ADMIN_IDS`` (если он задан)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._denied: set[int] = set()

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user: User | None = data.get("event_from_user")
        if user is None:
            return await handler(event, data)
        if self.settings.is_admin(user.id):
            return await handler(event, data)

        if user.id not in self._denied:
            self._denied.add(user.id)
            log.warning(
                "access.blocked user_id=%s username=%s", user.id, user.username or user.full_name
            )
        text = (
            "🚫 <b>Доступ закрыт</b>\n\n"
            f"Твой Telegram ID: <code>{user.id}</code>\n"
            "Попроси администратора добавить его в <code>ADMIN_IDS</code> в файле <code>.env</code>."
        )
        if isinstance(event, Message):
            await ui.safe_send(event.bot, event.chat.id, text)
        elif isinstance(event, CallbackQuery):
            await ui.answer_callback(event, "Доступ закрыт", alert=True)
            if event.message is not None and isinstance(event.message, Message):
                await ui.safe_send(event.bot, event.message.chat.id, text, kb.back_to_menu("Ок"))
        return None


class ErrorMiddleware(BaseMiddleware):
    """Ловит любые исключения хендлеров, логирует и сообщает пользователю."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        try:
            return await handler(event, data)
        except Exception as exc:  # noqa: BLE001 - последний рубеж
            log.exception("handler.error event=%s error=%s", type(event).__name__, exc)
            try:
                if isinstance(event, CallbackQuery):
                    await ui.answer_callback(event, "Ошибка, попробуй ещё раз", alert=True)
                    if isinstance(event.message, Message):
                        await ui.safe_send(
                            event.bot,
                            event.message.chat.id,
                            ui.error_text(f"{type(exc).__name__}: {exc}"),
                            kb.back_to_menu(),
                        )
                elif isinstance(event, Message):
                    await ui.safe_send(
                        event.bot,
                        event.chat.id,
                        ui.error_text(f"{type(exc).__name__}: {exc}"),
                        kb.back_to_menu(),
                    )
            except Exception as inner:  # noqa: BLE001
                log.error("handler.error.report_failed error=%s", inner)
            return None
