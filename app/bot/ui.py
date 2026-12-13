"""Хелперы UI: экранирование, безопасное редактирование сообщений, форматирование.

Все ответы бота идут с ``ParseMode.HTML`` (задан в DefaultBotProperties),
поэтому любой динамический текст обязан пройти через :func:`esc`.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Final

from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

from app.models import SearchTask, UserSettings, format_price
from app.utils.logging import get_logger
from app.utils.retry import async_retry

log = get_logger(__name__)

NO_PREVIEW: Final[LinkPreviewOptions] = LinkPreviewOptions(is_disabled=True)
MESSAGE_LIMIT: Final[int] = 4096
SEARCH_TITLE_LIMIT: Final[int] = 80
LIST_LIMIT: Final[int] = 30


def esc(value: object | None) -> str:
    """HTML-escape (как в html.escape из ТЗ)."""

    if value is None:
        return ""
    return html.escape(str(value), quote=False)


def fmt_dt(value: datetime | None) -> str:
    """UTC-дата в компактном виде ``13.12 10:05``."""

    if value is None:
        return "—"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%d.%m %H:%M")


def fmt_interval(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} сек"
    if seconds < 3600:
        return f"{seconds // 60} мин"
    return f"{seconds / 3600:.1f} ч".replace(".0", "")


def status_icon(active: bool) -> str:
    return "🟢" if active else "⏸"


def price_or_dash(value: int | None) -> str:
    return format_price(value) if value else "—"


def _clip(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1] + "…"


# --------------------------------------------------------------------------- #
#                           Безопасный edit/send                             #
# --------------------------------------------------------------------------- #

_EDIT_IGNORE_MARKERS: Final[tuple[str, ...]] = (
    "message is not modified",
    "message can't be edited",
    "message to edit not found",
)


def _is_ignorable(exc: TelegramBadRequest) -> bool:
    text = str(exc).lower()
    return any(marker in text for marker in _EDIT_IGNORE_MARKERS)


async def _tg_retry(func: Any, operation: str) -> Any:
    async def _run() -> Any:
        return await func()

    return await async_retry(
        _run,
        retries=2,
        base_delay=1.2,
        max_delay=30.0,
        retryable_exceptions=(
            TelegramRetryAfter,
            TelegramNetworkError,
        ),
        retry_after=lambda exc: (
            float(exc.retry_after) + 1.0 if isinstance(exc, TelegramRetryAfter) else None
        ),
        operation=operation,
    )


async def safe_edit(
    event: CallbackQuery | Message,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    *,
    disable_preview: bool = True,
) -> bool:
    """Редактирует сообщение под кнопкой (или отправляет новое, если не вышло)."""

    payload = text[:MESSAGE_LIMIT]
    preview = NO_PREVIEW if disable_preview else None

    if isinstance(event, CallbackQuery):
        message = event.message
        if isinstance(message, Message):
            try:
                if message.photo or message.video or message.document:
                    await _tg_retry(
                        lambda: message.edit_caption(
                            caption=payload[:1024],
                            parse_mode=None,
                            reply_markup=reply_markup,
                        ),
                        "edit_caption",
                    )
                else:
                    await _tg_retry(
                        lambda: message.edit_text(
                            text=payload,
                            reply_markup=reply_markup,
                            link_preview_options=preview,
                        ),
                        "edit_text",
                    )
                return True
            except TelegramBadRequest as exc:
                if _is_ignorable(exc):
                    return True
                log.warning("ui.edit_failed error=%s — отправляю новое сообщение", exc)
            except TelegramForbiddenError:
                log.warning("ui.edit_forbidden chat_id=%s", message.chat.id)
                return False
            except TelegramNetworkError as exc:
                log.error("ui.edit_network error=%s", exc)
                return False
        chat_id = message.chat.id if isinstance(message, Message) else event.from_user.id
        if chat_id is None:
            return False
        return await safe_send(event.bot if event.bot else None, chat_id, payload, reply_markup)

    if isinstance(event, Message):
        return await safe_send(event.bot, event.chat.id, payload, reply_markup, preview)
    return False


async def safe_send(
    bot: Any,
    chat_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    preview: LinkPreviewOptions | None = None,
) -> bool:
    """Отправляет новое сообщение с retry и без падений наружу."""

    if bot is None:
        return False
    try:
        await _tg_retry(
            lambda: bot.send_message(
                chat_id=chat_id,
                text=text[:MESSAGE_LIMIT],
                reply_markup=reply_markup,
                link_preview_options=preview or NO_PREVIEW,
            ),
            f"send_message chat_id={chat_id}",
        )
        return True
    except TelegramForbiddenError:
        log.warning("ui.send_forbidden chat_id=%s", chat_id)
        return False
    except TelegramBadRequest as exc:
        log.error("ui.send_bad_request chat_id=%s error=%s", chat_id, exc)
        return False
    except Exception as exc:  # noqa: BLE001 - UI не должен падать
        log.error("ui.send_failed chat_id=%s error=%s", chat_id, exc)
        return False


async def answer_callback(
    callback: CallbackQuery, text: str | None = None, *, alert: bool = False
) -> None:
    """Отвечает на callback (гасит «часики»), не падая на устаревших запросах."""

    try:
        await callback.answer(text=text[:200] if text else None, show_alert=alert)
    except TelegramBadRequest as exc:
        log.debug("ui.callback_answer_failed error=%s", exc)
    except Exception as exc:  # noqa: BLE001
        log.debug("ui.callback_answer_unexpected error=%s", exc)


# --------------------------------------------------------------------------- #
#                              Тексты экранов                                #
# --------------------------------------------------------------------------- #


def menu_text(user_name: str, searches: int, active: int) -> str:
    return (
        f"👋 Привет, <b>{esc(user_name)}</b>!\n\n"
        "Я слежу за выгодными объявлениями iPhone на Avito и присылаю лучшие предложения.\n\n"
        f"🔍 Поисков: <b>{searches}</b> (активных: <b>{active}</b>)\n\n"
        "Выбери раздел:"
    )


def searches_list_text(searches: Sequence[SearchTask]) -> str:
    if not searches:
        return (
            "🔍 <b>Мои поиски</b>\n\n"
            "Пока пусто. Добавь первый поиск по ссылке с Avito — "
            "я начну следить за ценами."
        )
    lines = ["🔍 <b>Мои поиски</b>", ""]
    for search in searches[:LIST_LIMIT]:
        limit = format_price(search.max_price) if search.max_price else "без лимита"
        chat = "📎 " if search.target_chat_id else ""
        lines.append(
            f"{status_icon(search.is_active)} <b>{esc(_clip(search.title, SEARCH_TITLE_LIMIT))}</b> — "
            f"{esc(limit)}{(' · ' + chat + 'группа') if chat else ''}"
        )
    if len(searches) > LIST_LIMIT:
        lines.append(f"…и ещё {len(searches) - LIST_LIMIT}")
    lines.append("")
    lines.append("Нажми на поиск, чтобы управлять:")
    return "\n".join(lines)


def search_card_text(
    search: SearchTask, running: bool = False, next_run: datetime | None = None
) -> str:
    chat = (
        f"📎 Группа/канал: <code>{search.target_chat_id}</code>"
        if search.target_chat_id
        else "📎 Группа: личка"
    )
    lines = [
        f"{status_icon(search.is_active)} <b>{esc(_clip(search.title, SEARCH_TITLE_LIMIT))}</b>",
        "",
        f"💵 Макс. цена: <b>{esc(price_or_dash(search.max_price))}</b>",
        f"📉 Скидка от рынка: <b>{search.discount_pct:.0f}%</b>",
        f"⭐ Мин. рейтинг: <b>{'любой' if search.min_rating is None else f'{search.min_rating:.1f}+'}</b>",
        f"👤 Только частные: <b>{'да' if search.only_private else 'нет'}</b>",
        chat,
        f"🚀 Инициализирован: <b>{'да' if search.is_initialized else 'нет (первый прогон)'}</b>",
        f"🕒 Следующий прогон: <b>{esc(fmt_dt(next_run))}</b>",
    ]
    if running:
        lines.insert(1, "⏳ <i>Выполняется…</i>")
    lines.extend(
        [
            "",
            f'🔗 <a href="{esc(search.url)}">Ссылка на Avito</a>',
            "",
            "Выбери действие:",
        ]
    )
    return "\n".join(lines)


def settings_text(settings: UserSettings, proxies_count: int, rules_count: int) -> str:
    drop = "включены" if settings.notify_price_drop else "выключены"
    rating = "любой" if settings.min_rating is None else f"{settings.min_rating:.1f}+"
    return (
        "⚙️ <b>Настройки парсера</b>\n\n"
        f"⏱ Интервал проверки: <b>{esc(fmt_interval(settings.check_interval_sec))}</b>\n"
        f"⭐ Мин. рейтинг продавца: <b>{esc(rating)}</b>\n"
        f"🔔 Уведомления о падении цены: <b>{drop}</b>\n"
        f"🌐 Прокси в пуле: <b>{proxies_count}</b>\n"
        f"🚫 Стоп-слов: <b>{len(settings.stop_words)}</b>\n"
        f"💰 Правил цен: <b>{rules_count}</b>\n"
    )


def stop_words_text(words: Sequence[str]) -> str:
    lines = ["🚫 <b>Стоп-слова</b>", ""]
    if not words:
        lines.append("<i>Список пуст — фильтрация по словам отключена.</i>")
    else:
        lines.append(f"Всего: <b>{len(words)}</b>")
        lines.append("")
        for word in words[:60]:
            lines.append(f"• {esc(word)}")
        if len(words) > 60:
            lines.append(f"…и ещё {len(words) - 60}")
    lines.append("")
    lines.append("Объявления, где встречается любое из слов, отбрасываются.")
    lines.append("<i>Аксессуары (чехол, стекло, коробка от) проверяются только в заголовке.</i>")
    return "\n".join(lines)


def price_rules_text(rules: Sequence[Any]) -> str:
    from app.services.deal_analyzer import format_model_key

    lines = ["💰 <b>Цены по моделям</b>", ""]
    if not rules:
        lines.append("<i>Пока нет правил. Добавь, например: <code>13 128 38000</code></i>")
    else:
        for rule in rules:
            lines.append(
                f"• <b>{esc(format_model_key(rule.model_key))}</b> → "
                f"до {esc(format_price(rule.max_price))}"
            )
            lines.append(f"  <i>правило #{rule.id}</i>")
    lines.append("")
    lines.append(
        "Формат ввода: <code>модель память цена</code> — например "
        "<code>13 128 38000</code>, <code>15 pro max 256 95000</code>, "
        "<code>14 128 = 45 000</code>"
    )
    return "\n".join(lines)


def help_text() -> str:
    return (
        "📖 <b>Как это работает</b>\n\n"
        "1️⃣ Нажми «➕ Добавить поиск» и вставь ссылку с Avito.\n"
        "2️⃣ Укажи название и, при желании, максимальную цену.\n"
        "3️⃣ Бот сохранит текущие объявления и перейдёт в режим слежения.\n\n"
        "<b>Когда приходит уведомление:</b>\n"
        "• появилось новое объявление и проходит фильтры; или\n"
        "• цена упала минимум на 5%; и\n"
        "• цена ≤ лимита поиска, ≤ лимита модели или ниже медианы рынка на N%.\n\n"
        "<b>Совет по ссылке:</b> открой Avito → нужный поиск → "
        "применив фильтры, нажми «Поделиться» → «Скопировать ссылку».\n\n"
        "Ссылка должна содержать город/категорию и параметры поиска, например:\n"
        f"<code>{esc('https://www.avito.ru/moskva/telefony?f=ASgBAgECAUXGmgwXeyJmcm9tIjozMDAwMCwidG8iOjYwMDAwfQ')}</code>"
    )


def url_help_text() -> str:
    return (
        "📖 <b>Как скопировать ссылку поиска Avito</b>\n\n"
        "🖥 <b>С компьютера:</b>\n"
        '1. Открой <a href="https://www.avito.ru">avito.ru</a> и введи запрос, например «iPhone 13».\n'
        "2. Выбери город и фильтры (цена, память, состояние).\n"
        "3. Скопируй адрес из строки браузера — он начинается с "
        "<code>https://www.avito.ru/...</code>\n\n"
        "📱 <b>С телефона:</b>\n"
        "1. Открой поиск в приложении Avito.\n"
        "2. Нажми «Поделиться» → «Скопировать ссылку».\n"
        "3. Пришли ссылку боту — я сам приведу её к нужному виду "
        "(домен www.avito.ru и сортировка по дате s=104).\n\n"
        "✅ Подходят ссылки <b>www.avito.ru</b> и <b>m.avito.ru</b>.\n"
        "❌ Не подходит ссылка на конкретное объявление (…_1234567890).\n\n"
        f"Пример:\n<code>{esc(URL_HINT_TEXT)}</code>"
    )


URL_HINT_TEXT: Final[str] = (
    "https://www.avito.ru/moskva/telefony/mobilnye_telefony/"
    "apple-ASgBAgICAUS0A86oAaED?f=ASgBAgECAUXGmgwXeyJmcm9tIjozMDAwMCwidG8iOjYwMDAwfQ"
)


def blacklist_text(entries: Sequence[Any]) -> str:
    from app.services.deal_analyzer import format_model_key

    lines = ["🗑 <b>Чёрный список</b>", ""]
    if not entries:
        lines.append("<i>Пусто. Сюда попадают модели и продавцы, скрытые кнопкой «🔕 В ЧС».</i>")
    else:
        for entry in entries:
            if entry.model_key:
                shown = entry.model_key.replace("_", " ")
                lines.append(f"📱 {esc(format_model_key(shown))}")
            if entry.seller_key:
                lines.append(f"👤 продавец <code>{esc(entry.seller_key)}</code>")
            if entry.comment:
                lines.append(f"   <i>{esc(entry.comment)}</i>")
    lines.append("")
    lines.append("Нажми на запись, чтобы удалить её из списка.")
    return "\n".join(lines)


def error_text(details: str | None = None) -> str:
    base = "⚠️ Что-то пошло не так. Попробуй ещё раз или вернись в меню."
    if details:
        return f"{base}\n\n<code>{esc(details[:300])}</code>"
    return base
