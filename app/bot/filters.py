"""Фильтры доступа: белый список ADMIN_IDS (пустой = доступ всем)."""

from __future__ import annotations

from typing import Any

from aiogram.filters import BaseFilter, CommandObject
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.config import Settings
from app.utils.logging import get_logger

log = get_logger(__name__)


class AccessFilter(BaseFilter):
    """Пропускает только пользователей из ``ADMIN_IDS``.

    Если ``ADMIN_IDS`` пуст — доступ разрешён всем (см. :meth:`Settings.is_admin`).
    Эффективный пользователь для callback — владелец нажатия.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def __call__(self, event: TelegramObject, **kwargs: Any) -> bool:
        user_id = extract_user_id(event)
        if user_id is None:
            log.warning("access.denied reason=no_user event=%s", type(event).__name__)
            return False
        allowed = self.settings.is_admin(user_id)
        if not allowed:
            log.warning("access.denied user_id=%s", user_id)
        return allowed


def extract_user_id(event: TelegramObject) -> int | None:
    if isinstance(event, Message | CallbackQuery) and event.from_user is not None:
        return event.from_user.id
    return None


class CommandStartFilter(BaseFilter):
    """``/start`` и ``/start payload`` (payload пока не используется, но не ломает)."""

    async def __call__(self, message: Message, command: CommandObject | None = None) -> bool:
        if command is None:
            return False
        return command.command.lower() == "start"
