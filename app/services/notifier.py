"""Доставка уведомлений в Telegram: экранирование, retry, fallback photo->text.

Всё, что приходит из внешнего мира (title, description, имя продавца),
перед вставкой в HTML-сообщение проходит через :func:`html.escape`.
"""

from __future__ import annotations

import asyncio
import html
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Final

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramMigrateToChat,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
)
from app.models import DealEvaluation, SearchTask, format_price
from app.utils.logging import get_logger
from app.utils.retry import async_retry

log = get_logger(__name__)

CAPTION_LIMIT: Final[int] = 1024
TEXT_LIMIT: Final[int] = 4096
DESCRIPTION_LIMIT: Final[int] = 240
TITLE_LIMIT: Final[int] = 120

_UNSAFE_TAG_RE: Final[re.Pattern[str]] = re.compile(r"</?[A-Za-z][^<>]{0,100}>")


def esc(value: object | None) -> str:
    """HTML-экранирование любого динамического текста для ParseMode.HTML."""

    if value is None:
        return ""
    return html.escape(str(value), quote=False)


def strip_html(value: str) -> str:
    """Убирает похожие на теги фрагменты (после экранирования они безопасны)."""

    return _UNSAFE_TAG_RE.sub(" ", value)


def truncate(value: str, limit: int) -> str:
    """Обрезает по границе слова и добавляет «…»."""

    text = " ".join((value or "").split())
    if len(text) <= limit:
        return text
    cut = text[: max(0, limit - 1)]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,.;:-") + "…"


def sanitize_text(value: str | None, limit: int = DESCRIPTION_LIMIT) -> str:
    """Экранирует и обрезает пользовательский текст."""

    return esc(truncate(strip_html(value or ""), limit))


@dataclass(slots=True, frozen=True)
class NotificationResult:
    """Итог отправки одного уведомления."""

    ok: bool
    message_id: int | None = None
    as_photo: bool = False
    error: str | None = None
    migrated_chat_id: int | None = None


def build_item_keyboard(
    evaluation: DealEvaluation,
    search: SearchTask,
) -> InlineKeyboardMarkup:
    """Кнопки под карточкой: «Открыть на Avito» + «🔕 В ЧС»."""

    item = evaluation.item
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="🌐 Открыть на Avito", url=item.canonical_url())]
    ]
    model_key = (evaluation.model_key or "")[:48]
    seller_key = (item.seller_id or "")[:48]
    rows.append(
        [
            InlineKeyboardButton(
                text="🔕 В ЧС (модель)",
                callback_data=f"bl:m:{search.id}:{model_key}" if model_key else "bl:noop",
            ),
            InlineKeyboardButton(
                text="🔕 Продавец",
                callback_data=f"bl:s:{search.id}:{seller_key}" if seller_key else "bl:noop",
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_item_message(evaluation: DealEvaluation, search: SearchTask) -> str:
    """Собирает HTML-карточку объявления (все поля экранированы)."""

    item = evaluation.item
    title = sanitize_text(item.title or "Без названия", TITLE_LIMIT)
    price = format_price(item.price)
    badges = " ".join(esc(badge) for badge in item.badges[:3])
    badges_line = f" {badges}" if badges else ""

    rating = item.seller_rating
    if rating is not None:
        rating_text = f"{rating:.1f}"
    else:
        rating_text = "—"
    reviews = item.reviews_count
    reviews_text = f"{reviews} отз." if reviews is not None else "нет отзывов"
    seller_type = item.seller_type.label

    reason = sanitize_text(evaluation.reason, 320) or "подходит под фильтры"
    description = sanitize_text(item.description, DESCRIPTION_LIMIT)
    if description:
        description_block = f"\n<blockquote>{description}</blockquote>"
    else:
        description_block = ""

    url = esc(item.canonical_url())
    search_title = sanitize_text(search.title, 80)

    return (
        f"🔗 <b>{title}</b>\n"
        f"💵 <b>{esc(price)}</b>{badges_line}\n"
        f"⭐ Рейтинг: {esc(rating_text)} ({esc(reviews_text)}) | {esc(seller_type)}\n"
        f"\n"
        f"🔎 Поиск: «{search_title}»\n"
        f"🎯 {reason}\n"
        f"{description_block}\n"
        f"\n"
        f"{url}"
    )


def build_initial_summary(
    search: SearchTask,
    evaluations: list[DealEvaluation],
    scanned: int,
) -> str:
    """Сообщение-заголовок к первым 1–3 находкам при инициализации поиска."""

    lines = [
        f"🚀 <b>Поиск запущен</b>: «{sanitize_text(search.title, 80)}»",
        f"Просмотрено объявлений: <b>{scanned}</b>",
        f"Взято на заметку: <b>{len(evaluations)}</b>",
        "",
        "Дальше буду присылать только новые объявления и падения цены "
        f"от {search.discount_pct:.0f}% и ниже лимитов.",
    ]
    return "\n".join(lines)


class TelegramNotifier:
    """Отправка сообщений с retry, обработкой 403/429 и фолбэком photo->text."""

    def __init__(self, bot: Bot, concurrency: int = 2) -> None:
        self.bot = bot
        self._semaphore = asyncio.Semaphore(max(1, concurrency))

    # ------------------------------------------------------------------ #
    @staticmethod
    def _is_retryable(exc: BaseException) -> bool:
        if isinstance(exc, TelegramRetryAfter):
            return True
        return isinstance(exc, TelegramNetworkError | TelegramServerError | asyncio.TimeoutError)

    @staticmethod
    def _retry_hint(exc: BaseException) -> float | None:
        if isinstance(exc, TelegramRetryAfter):
            return float(exc.retry_after) + 1.0
        return None

    async def _call(self, factory: Callable[[], Awaitable[Any]], operation: str) -> Any:
        """Вызывает фабрику корутин с ретраями (TelegramRetryAfter/сеть)."""

        async def _run() -> Any:
            return await factory()

        return await async_retry(
            _run,
            retries=3,
            base_delay=1.5,
            max_delay=60.0,
            retryable_exceptions=(
                TelegramRetryAfter,
                TelegramNetworkError,
                TelegramServerError,
                asyncio.TimeoutError,
            ),
            should_retry=self._is_retryable,
            retry_after=self._retry_hint,
            operation=operation,
        )

    # ------------------------------------------------------------------ #
    async def send_item(
        self,
        chat_id: int,
        evaluation: DealEvaluation,
        search: SearchTask,
    ) -> NotificationResult:
        """Отправляет карточку объявления в личку/группу/канал."""

        text = build_item_message(evaluation, search)
        keyboard = build_item_keyboard(evaluation, search)
        photo = evaluation.item.image_url

        async with self._semaphore:
            if photo:
                try:
                    message = await self._call(
                        lambda: self.bot.send_photo(
                            chat_id=chat_id,
                            photo=photo,
                            caption=text[:CAPTION_LIMIT],
                            parse_mode=ParseMode.HTML,
                            reply_markup=keyboard,
                        ),
                        operation=f"send_photo chat_id={chat_id}",
                    )
                    return NotificationResult(
                        ok=True,
                        message_id=getattr(message, "message_id", None),
                        as_photo=True,
                    )
                except TelegramBadRequest as exc:
                    log.warning(
                        "notify.photo_failed chat_id=%s item=%s error=%s",
                        chat_id,
                        evaluation.item.item_id,
                        exc,
                    )
                except TelegramForbiddenError as exc:
                    log.error("notify.forbidden chat_id=%s error=%s", chat_id, exc)
                    return NotificationResult(ok=False, error="forbidden")
                except TelegramMigrateToChat as exc:
                    log.warning("notify.migrate chat_id=%s new=%s", chat_id, exc.migrate_to_chat_id)
                    return NotificationResult(
                        ok=False, error="migrated", migrated_chat_id=exc.migrate_to_chat_id
                    )

            try:
                message = await self._call(
                    lambda: self.bot.send_message(
                        chat_id=chat_id,
                        text=text[:TEXT_LIMIT],
                        parse_mode=ParseMode.HTML,
                        reply_markup=keyboard,
                        link_preview_options=LinkPreviewOptions(is_disabled=True),
                    ),
                    operation=f"send_message chat_id={chat_id}",
                )
            except TelegramForbiddenError as exc:
                log.error("notify.forbidden chat_id=%s error=%s", chat_id, exc)
                return NotificationResult(ok=False, error="forbidden")
            except TelegramMigrateToChat as exc:
                log.warning("notify.migrate chat_id=%s new=%s", chat_id, exc.migrate_to_chat_id)
                return NotificationResult(
                    ok=False, error="migrated", migrated_chat_id=exc.migrate_to_chat_id
                )
            except TelegramBadRequest as exc:
                log.error(
                    "notify.bad_request chat_id=%s item=%s error=%s",
                    chat_id,
                    evaluation.item.item_id,
                    exc,
                )
                fallback = self._plain_text(evaluation, search)
                try:
                    message = await self._call(
                        lambda: self.bot.send_message(
                            chat_id=chat_id,
                            text=fallback,
                            reply_markup=keyboard,
                            link_preview_options=LinkPreviewOptions(is_disabled=True),
                        ),
                        operation=f"send_message_plain chat_id={chat_id}",
                    )
                except Exception as inner:  # noqa: BLE001 - последний рубеж
                    log.error("notify.failed chat_id=%s error=%s", chat_id, inner)
                    return NotificationResult(ok=False, error=str(inner))
            except Exception as exc:  # noqa: BLE001
                log.error("notify.unexpected chat_id=%s error=%s", chat_id, exc)
                return NotificationResult(ok=False, error=str(exc))

            return NotificationResult(ok=True, message_id=getattr(message, "message_id", None))

    @staticmethod
    def _plain_text(evaluation: DealEvaluation, search: SearchTask) -> str:
        """Резервный plain-text вариант (без parse_mode) на случай bad_request."""

        item = evaluation.item
        return (
            f"{strip_html(truncate(item.title, TITLE_LIMIT))}\n"
            f"{format_price(item.price)}\n"
            f"Рейтинг: {item.seller_rating or '—'} | {item.seller_type.label}\n"
            f"Поиск: {strip_html(truncate(search.title, 80))}\n"
            f"{strip_html(truncate(evaluation.reason, 280))}\n"
            f"{item.canonical_url()}"
        )[:TEXT_LIMIT]

    # ------------------------------------------------------------------ #
    async def send_text(
        self,
        chat_id: int,
        text: str,
        keyboard: InlineKeyboardMarkup | None = None,
    ) -> NotificationResult:
        """Служебное сообщение (уже подготовленный HTML)."""

        async with self._semaphore:
            try:
                message = await self._call(
                    lambda: self.bot.send_message(
                        chat_id=chat_id,
                        text=text[:TEXT_LIMIT],
                        parse_mode=ParseMode.HTML,
                        reply_markup=keyboard,
                        link_preview_options=LinkPreviewOptions(is_disabled=True),
                    ),
                    operation=f"send_text chat_id={chat_id}",
                )
            except TelegramForbiddenError as exc:
                log.error("notify.text_forbidden chat_id=%s error=%s", chat_id, exc)
                return NotificationResult(ok=False, error="forbidden")
            except TelegramRetryAfter as exc:
                log.warning("notify.text_flood chat_id=%s retry_after=%s", chat_id, exc.retry_after)
                return NotificationResult(ok=False, error="flood")
            except Exception as exc:  # noqa: BLE001
                log.error("notify.text_failed chat_id=%s error=%s", chat_id, exc)
                return NotificationResult(ok=False, error=str(exc))
            return NotificationResult(ok=True, message_id=getattr(message, "message_id", None))
