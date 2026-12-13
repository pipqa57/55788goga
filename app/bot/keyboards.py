"""Все inline-клавиатуры бота (callback_data — короткие ASCII-строки).

Соглашение по ``callback_data``::

    menu:<section>              — переход по главному меню
    search:<id>                 — карточка поиска
    search:<id>:<action>[:arg]  — действие над поиском
    add:url|title|price|skip|cancel
    rules:add|del:<id>|back|list
    words:add|remove|reset|list|del:<index>
    set:<key>:<value>           — настройки парсера
    proxy:add|check|clear|back
    bl:m:<search_id>:<model>    — «в ЧС» по модели
    bl:s:<search_id>:<seller>   — «в ЧС» по продавцу
    bl:undo|<del:<id>>|list
    noop                        — пустой обработчик (для кнопок-заглушек UI)
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Final

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.models import BlacklistEntry, ModelPriceRule, SearchTask, format_price
from app.services.worker import describe_interval

MAX_CALLBACK_LEN: Final[int] = 64
SEARCH_BUTTON_LIMIT: Final[int] = 46
URL_HINT: Final[str] = (
    "https://www.avito.ru/moskva/telefony/mobilnye_telefony/apple-ASgBAgICAUS0A86oAaED"
)


def _btn(text: str, callback_data: str) -> InlineKeyboardButton:
    if len(callback_data.encode()) > MAX_CALLBACK_LEN:
        callback_data = callback_data[:24] + "…trunc"
    return InlineKeyboardButton(text=text, callback_data=callback_data)


def _clip(value: str, limit: int = SEARCH_BUTTON_LIMIT) -> str:
    text = " ".join(value.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


# --------------------------------------------------------------------------- #
#                                Главное меню                                 #
# --------------------------------------------------------------------------- #


def main_menu(is_admin: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("🔍 Мои поиски", "menu:searches"))
    builder.row(_btn("➕ Добавить поиск", "menu:add"))
    builder.row(
        _btn("💰 Цены по моделям", "menu:prices"),
        _btn("🚫 Стоп-слова", "menu:words"),
    )
    builder.row(_btn("⚙️ Настройки парсера", "menu:settings"))
    builder.row(
        _btn("📊 Статус воркера", "menu:status"),
        _btn("🗑 Чёрный список", "menu:blacklist"),
    )
    builder.row(_btn("📖 Помощь", "menu:help"))
    return builder.as_markup()


def back_to_menu(text: str = "⬅️ В меню") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn(text, "menu:main")]])


def help_back() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("📖 Как скопировать ссылку", "menu:url_help"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


# --------------------------------------------------------------------------- #
#                              Список поисков                                #
# --------------------------------------------------------------------------- #


def searches_list(searches: Sequence[SearchTask]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for search in searches:
        if search.id is None:
            continue
        status = "🟢" if search.is_active else "⏸"
        price = format_price(search.max_price) if search.max_price else "без лимита"
        builder.row(_btn(f"{status} {_clip(search.title)} · {price}", f"search:{search.id}"))
    builder.row(_btn("➕ Добавить поиск", "menu:add"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


def searches_empty() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("➕ Добавить поиск", "menu:add"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


# --------------------------------------------------------------------------- #
#                             Карточка поиска                                #
# --------------------------------------------------------------------------- #


def search_card(search: SearchTask, is_running: bool = False) -> InlineKeyboardMarkup:
    if search.id is None:
        return back_to_menu()
    sid = search.id
    toggle_text = "⏸ Пауза" if search.is_active else "▶️ Включить"
    chat_text = "📎 Группа привязана" if search.target_chat_id else "📎 Привязать группу/канал"
    builder = InlineKeyboardBuilder()
    builder.row(_btn(toggle_text, f"search:{sid}:toggle"))
    builder.row(
        _btn("💵 Макс. цена", f"search:{sid}:price"),
        _btn("📉 % от рынка", f"search:{sid}:discount"),
    )
    builder.row(
        _btn("👤 Только частные" + (" ✅" if search.only_private else ""), f"search:{sid}:private")
    )
    builder.row(_btn("⭐ Мин. рейтинг", f"search:{sid}:rating"))
    builder.row(_btn(chat_text, f"search:{sid}:chat"))
    if is_running:
        builder.row(_btn("⏳ Уже выполняется…", f"search:{sid}"))
    else:
        builder.row(_btn("🚀 Прогнать сейчас", f"search:{sid}:run"))
    builder.row(_btn("🔍 Показать топ-3", f"search:{sid}:preview"))
    builder.row(_btn("🧨 Удалить поиск", f"search:{sid}:del"))
    builder.row(_btn("⬅️ К списку", "menu:searches"))
    return builder.as_markup()


def confirm_delete(search_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("🗑 Да, удалить", f"search:{search_id}:del_yes"))
    builder.row(_btn("⬅️ Отмена", f"search:{search_id}"))
    return builder.as_markup()


def confirm_unbind(search_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("📎 Ввести chat_id", f"search:{search_id}:chat_manual"))
    builder.row(_btn("❌ Отвязать группу", f"search:{search_id}:chat_clear"))
    builder.row(_btn("⬅️ Назад", f"search:{search_id}"))
    return builder.as_markup()


def rating_choice(search_id: int, current: float | None) -> InlineKeyboardMarkup:
    options: list[tuple[str, str, float | None]] = [
        ("Любой", "any", None),
        ("4.0+", "40", 4.0),
        ("4.5+", "45", 4.5),
        ("4.8+", "48", 4.8),
    ]
    builder = InlineKeyboardBuilder()
    row: list[InlineKeyboardButton] = []
    for label, value, rating in options:
        mark = " ✅" if current == rating else ""
        row.append(_btn(f"{label}{mark}", f"search:{search_id}:rating_set:{value}"))
    builder.row(*row)
    builder.row(_btn("⬅️ Назад", f"search:{search_id}"))
    return builder.as_markup()


def discount_choice(search_id: int, current: float) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    row: list[InlineKeyboardButton] = []
    for value in (5, 10, 15, 20, 25):
        mark = " ✅" if abs(current - value) < 0.01 else ""
        row.append(_btn(f"{value}%{mark}", f"search:{search_id}:discount_set:{value}"))
    builder.row(*row)
    builder.row(_btn("✍️ Ввести вручную", f"search:{search_id}:discount_manual"))
    builder.row(_btn("⬅️ Назад", f"search:{search_id}"))
    return builder.as_markup()


def price_edit_choice(search_id: int, current: int | None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("✍️ Ввести сумму", f"search:{search_id}:price_manual"))
    if current is not None:
        builder.row(_btn("🧹 Убрать лимит", f"search:{search_id}:price_clear"))
    builder.row(_btn("⬅️ Назад", f"search:{search_id}"))
    return builder.as_markup()


# --------------------------------------------------------------------------- #
#                            Мастер добавления                               #
# --------------------------------------------------------------------------- #


def add_search_step(step: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if step == "url":
        builder.row(_btn("📖 Как правильно скопировать ссылку", "menu:url_help"))
        builder.row(_btn("❌ Отмена", "add:cancel"))
    elif step == "title":
        builder.row(_btn("⏭ Автоназвание", "add:auto_title"))
        builder.row(_btn("❌ Отмена", "add:cancel"))
    elif step == "price":
        builder.row(_btn("⏭ Пропустить (по таблице моделей / % рынка)", "add:skip_price"))
        builder.row(_btn("❌ Отмена", "add:cancel"))
    else:
        builder.row(_btn("❌ Отмена", "add:cancel"))
    return builder.as_markup()


def cancel_only() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("❌ Отмена", "add:cancel")]])


def url_help(has_back_to_add: bool = True) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🌐 Открыть Avito", url="https://www.avito.ru/moskva/telefony")
    )
    if has_back_to_add:
        builder.row(_btn("⬅️ Назад к добавлению", "menu:add"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


# --------------------------------------------------------------------------- #
#                            Цены по моделям                                 #
# --------------------------------------------------------------------------- #


def price_rules_list(rules: Sequence[ModelPriceRule]) -> InlineKeyboardMarkup:
    from app.services.deal_analyzer import format_model_key

    builder = InlineKeyboardBuilder()
    for rule in rules:
        if rule.id is None:
            continue
        builder.row(
            _btn(
                f"❌ {_clip(format_model_key(rule.model_key), 30)} → {format_price(rule.max_price)}",
                f"rules:del:{rule.id}",
            )
        )
    builder.row(_btn("➕ Добавить правило", "rules:add"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


def price_rules_empty() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("➕ Добавить правило", "rules:add"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


# --------------------------------------------------------------------------- #
#                               Стоп-слова                                   #
# --------------------------------------------------------------------------- #


def stop_words_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("➕ Добавить слова", "words:add"))
    builder.row(_btn("➖ Удалить слово", "words:remove"))
    builder.row(_btn("♻️ Сбросить к стандартным", "words:reset"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


def stop_words_delete(
    words: Sequence[str], page: int = 0, per_page: int = 12
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    start = page * per_page
    chunk = words[start : start + per_page]
    for offset, word in enumerate(chunk):
        index = start + offset
        builder.row(_btn(f"❌ {_clip(word, 40)}", f"words:del:{index}"))
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(_btn("⬅️", f"words:page:{page - 1}"))
    if start + per_page < len(words):
        nav.append(_btn("➡️", f"words:page:{page + 1}"))
    if nav:
        builder.row(*nav)
    builder.row(_btn("✍️ Ввести слово вручную", "words:remove_manual"))
    builder.row(_btn("⬅️ Назад", "menu:words"))
    return builder.as_markup()


# --------------------------------------------------------------------------- #
#                           Настройки парсера                                #
# --------------------------------------------------------------------------- #


def settings_menu(
    interval: int,
    min_rating: float | None,
    notify_drop: bool,
    proxies_count: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    intervals = [(30, "30с"), (60, "1м"), (180, "3м"), (300, "5м"), (900, "15м")]
    row: list[InlineKeyboardButton] = []
    for seconds, label in intervals:
        mark = " ✅" if interval == seconds else ""
        row.append(_btn(f"{label}{mark}", f"set:interval:{seconds}"))
    builder.row(*row)
    builder.row(_btn(f"⏱ Интервал: {describe_interval(interval)}", "set:interval_info"))

    ratings = [(None, "любой"), (4.0, "4.0+"), (4.5, "4.5+"), (4.8, "4.8+")]
    rating_row: list[InlineKeyboardButton] = []
    for value, label in ratings:
        mark = (
            " ✅"
            if (min_rating is None and value is None)
            or (value is not None and min_rating is not None and abs(min_rating - value) < 0.01)
            else ""
        )
        code = "any" if value is None else str(value).replace(".", "")
        rating_row.append(_btn(f"⭐{label}{mark}", f"set:rating:{code}"))
    builder.row(*rating_row)

    drop_label = (
        "🔔 Уведомлять о падении цены: ВКЛ" if notify_drop else "🔕 Уведомлять о падении цены: ВЫКЛ"
    )
    builder.row(_btn(drop_label, "set:drop:toggle"))
    builder.row(_btn(f"🌐 Прокси ({proxies_count})", "proxy:menu"))
    builder.row(_btn("📊 Статус воркера", "menu:status"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


def proxies_menu(count: int, available: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("➕ Добавить прокси", "proxy:add"))
    builder.row(_btn("🧪 Проверить все", "proxy:check"))
    builder.row(_btn("🧹 Очистить пул", "proxy:clear"))
    builder.row(_btn(f"ℹ️ Активно {available} из {count}", "proxy:info"))
    builder.row(_btn("⬅️ Назад", "menu:settings"))
    return builder.as_markup()


def status_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_btn("🔄 Обновить", "menu:status"))
    builder.row(_btn("🧪 Проверить прокси", "proxy:check"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


# --------------------------------------------------------------------------- #
#                              Чёрный список                                 #
# --------------------------------------------------------------------------- #


def blacklist_menu(entries: Sequence[BlacklistEntry]) -> InlineKeyboardMarkup:
    from app.services.deal_analyzer import format_model_key

    builder = InlineKeyboardBuilder()
    for entry in entries[:12]:
        if entry.model_key:
            label = f"📱 {_clip(format_model_key(entry.model_key.replace('_', ' ')), 34)}"
        else:
            label = f"👤 {_clip(entry.seller_key or '—', 34)}"
        builder.row(_btn(f"❌ {label}", f"bl:del:{entry.id}"))
    builder.row(_btn("⬅️ В меню", "menu:main"))
    return builder.as_markup()


def blacklist_offer(
    search_id: int, model_key: str | None, seller_key: str | None
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if model_key:
        builder.row(_btn("🔕 Скрыть модель", f"bl:m:{search_id}:{model_key}"))
    if seller_key:
        builder.row(_btn("🔕 Скрыть модель и продавца", f"bl:both:{search_id}:{model_key or '-'}"))
    builder.row(_btn("⬅️ Не надо", "bl:noop"))
    return builder.as_markup()


# --------------------------------------------------------------------------- #
#                     Reply-клавиатура (нижняя, для запуска)                  #
# --------------------------------------------------------------------------- #


def main_reply_keyboard() -> ReplyKeyboardMarkup:
    """Постоянная нижняя клавиатура — быстрый доступ к меню."""

    keyboard = [
        [KeyboardButton(text="🔍 Поиски"), KeyboardButton(text="➕ Добавить")],
        [KeyboardButton(text="⚙️ Настройки"), KeyboardButton(text="📊 Статус")],
    ]
    return ReplyKeyboardMarkup(
        keyboard=keyboard, resize_keyboard=True, input_field_placeholder="Меню бота"
    )


def remove_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[], resize_keyboard=True)


def paginate(
    items: Iterable[tuple[str, str]],
    page: int,
    per_page: int,
    prefix: str,
    back_callback: str = "menu:main",
) -> InlineKeyboardMarkup:
    """Универсальный пагинатор (используется в длинных списках)."""

    rows = list(items)
    start = page * per_page
    chunk = rows[start : start + per_page]
    builder = InlineKeyboardBuilder()
    for text, callback in chunk:
        builder.row(_btn(text, callback))
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(_btn("⬅️", f"{prefix}:page:{page - 1}"))
    if start + per_page < len(rows):
        nav.append(_btn("➡️", f"{prefix}:page:{page + 1}"))
    if nav:
        builder.row(*nav)
    builder.row(_btn("⬅️ В меню", back_callback))
    return builder.as_markup()
