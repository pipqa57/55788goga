"""Общий контекст бота + хелперы для FSM-ввода.

``BotContext`` собирается один раз в :mod:`app.main` и передаётся во все
фабрики роутеров (``build_router(ctx)``), поэтому хендлеры не используют
глобальные переменные и легко тестируются.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardMarkup, Message

from app.config import Settings
from app.services.avito_client import AvitoClient
from app.services.notifier import TelegramNotifier
from app.services.worker import Worker
from app.storage.db import Database
from app.utils.logging import get_logger

log = get_logger(__name__)

PROMPT_KEY: Final[str] = "prompt_message_id"
RETURN_TO_KEY: Final[str] = "return_to"
MENU_BUTTONS: Final[tuple[str, ...]] = (
    "🔍 Поиски",
    "➕ Добавить",
    "⚙️ Настройки",
    "📊 Статус",
)


@dataclass(slots=True)
class BotContext:
    """Зависимости приложения, доступные хендлерам."""

    settings: Settings
    db: Database
    worker: Worker
    avito: AvitoClient
    notifier: TelegramNotifier
    bot: Bot


async def ask_input(
    message: Message,
    state: FSMContext,
    text: str,
    keyboard: InlineKeyboardMarkup | None = None,
    *,
    return_to: str | None = None,
) -> Message:
    """Отправляет приглашение к вводу и запоминает его id в FSM."""

    prompt = await message.answer(text, reply_markup=keyboard)
    await state.update_data({PROMPT_KEY: prompt.message_id})
    if return_to is not None:
        await state.update_data({RETURN_TO_KEY: return_to})
    return prompt


async def consume_input(message: Message, state: FSMContext) -> None:
    """Удаляет сообщение пользователя и приглашение к вводу (чистим чат)."""

    data = await state.get_data()
    prompt_id = data.get(PROMPT_KEY)
    if isinstance(prompt_id, int) and message.bot is not None:
        try:
            await message.bot.delete_message(message.chat.id, prompt_id)
        except Exception as exc:  # noqa: BLE001 - удаление не критично
            log.debug("prompts.delete_failed message_id=%s error=%s", prompt_id, exc)
    try:
        await message.delete()
    except Exception as exc:  # noqa: BLE001
        log.debug("prompts.delete_user_failed error=%s", exc)
    await state.update_data({PROMPT_KEY: None})


async def get_return_to(state: FSMContext, default: str = "menu:main") -> str:
    data = await state.get_data()
    value = data.get(RETURN_TO_KEY)
    return str(value) if isinstance(value, str) and value else default


def parse_int(raw: str) -> int | None:
    """«38 000 ₽» -> 38000, «12к» -> 12000, мусор -> None."""

    text = (raw or "").strip().lower().replace("\u00a0", " ")
    multiplier = 1
    if text.endswith(("к", "k", "тыс", "тыс.")):
        multiplier = 1_000
        text = text.rstrip("кkтыс.")
    cleaned = "".join(ch for ch in text if ch.isdigit())
    if not cleaned:
        return None
    value = int(cleaned) * multiplier
    return value if value > 0 else None


def parse_chat_id(raw: str) -> int | None:
    """Принимает ``-1001234567890``, ``https://t.me/username`` (только числовой id)."""

    text = (raw or "").strip()
    if text.startswith("https://t.me/") or text.startswith("@"):
        return None
    try:
        return int(text)
    except ValueError:
        return None
