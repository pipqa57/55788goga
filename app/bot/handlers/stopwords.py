"""«🚫 Стоп-слова»: просмотр, добавление через запятую, удаление по кнопке/вводу."""

from __future__ import annotations

from typing import Final

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards as kb
from app.bot import ui
from app.bot.context import BotContext, ask_input, consume_input, parse_int
from app.bot.states import StopWordsStates
from app.services.deal_analyzer import DEFAULT_STOP_WORDS, normalize_text
from app.storage.db import DEFAULT_STOP_WORDS as DB_DEFAULT_STOP_WORDS
from app.utils.logging import get_logger

log = get_logger(__name__)

WORDS_PER_PAGE: Final[int] = 12
MAX_STOP_WORDS: Final[int] = 300


def _clean_word(raw: str) -> str:
    """Нормализует слово как в анализаторе (lower, без пунктуации)."""

    word = normalize_text(raw)
    return word.strip(" -")


async def _get_words(ctx: BotContext, user_id: int) -> list[str]:
    settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
    return list(settings.stop_words)


async def show_stopwords(ctx: BotContext, message: Message) -> None:
    if message.from_user is None:
        return
    words = await _get_words(ctx, message.from_user.id)
    await message.answer(ui.stop_words_text(words), reply_markup=kb.stop_words_menu())


def build_router(ctx: BotContext) -> Router:
    router = Router(name="stopwords")

    # ------------------------------------------------------------------ #
    @router.callback_query(F.data == "menu:words")
    async def cb_menu(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await ui.answer_callback(callback)
        words = await _get_words(ctx, callback.from_user.id)
        await ui.safe_edit(callback, ui.stop_words_text(words), kb.stop_words_menu())

    @router.callback_query(F.data == "words:add")
    async def cb_add(callback: CallbackQuery, state: FSMContext) -> None:
        await ui.answer_callback(callback)
        await state.set_state(StopWordsStates.waiting_add)
        await state.update_data({"return_to": "menu:words"})
        if isinstance(callback.message, Message):
            await ask_input(
                callback.message,
                state,
                "➕ <b>Добавить стоп-слова</b>\n\n"
                "Пришли слова через запятую, например:\n"
                "<code>витрина, нет коробки, европейка</code>\n\n"
                "Каждое слово проверяется без учёта регистра; "
                "фразу «без ремонта» бот не считает стоп-словом «ремонт».",
                kb.cancel_only(),
                return_to="menu:words",
            )

    @router.callback_query(F.data == "words:remove")
    async def cb_remove(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback)
        words = await _get_words(ctx, callback.from_user.id)
        if not words:
            await ui.safe_edit(
                callback,
                "🚫 Список стоп-слов пуст — удалять нечего.",
                kb.stop_words_menu(),
            )
            return
        await ui.safe_edit(
            callback,
            ui.stop_words_text(words) + "\n\nНажми на слово, чтобы удалить:",
            kb.stop_words_delete(words, page=0, per_page=WORDS_PER_PAGE),
        )

    @router.callback_query(F.data.regexp(r"^words:page:\d+$"))
    async def cb_page(callback: CallbackQuery) -> None:
        page = int((callback.data or "").split(":")[2])
        await ui.answer_callback(callback)
        words = await _get_words(ctx, callback.from_user.id)
        await ui.safe_edit(
            callback,
            ui.stop_words_text(words) + "\n\nНажми на слово, чтобы удалить:",
            kb.stop_words_delete(words, page=page, per_page=WORDS_PER_PAGE),
        )

    @router.callback_query(F.data.regexp(r"^words:del:\d+$"))
    async def cb_delete(callback: CallbackQuery) -> None:
        index = int((callback.data or "").split(":")[2])
        user_id = callback.from_user.id
        settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
        words = list(settings.stop_words)
        if not 0 <= index < len(words):
            await ui.answer_callback(callback, "Уже удалено")
            return
        removed = words.pop(index)
        settings.stop_words = words
        await ctx.db.save_user_settings(settings)
        await ui.answer_callback(callback, f"Удалено: {removed[:40]}")
        await ui.safe_edit(
            callback,
            ui.stop_words_text(words) + "\n\nНажми на слово, чтобы удалить:",
            kb.stop_words_delete(words, page=0, per_page=WORDS_PER_PAGE)
            if words
            else kb.stop_words_menu(),
        )

    @router.callback_query(F.data == "words:remove_manual")
    async def cb_remove_manual(callback: CallbackQuery, state: FSMContext) -> None:
        await ui.answer_callback(callback)
        await state.set_state(StopWordsStates.waiting_remove)
        await state.update_data({"return_to": "menu:words"})
        if isinstance(callback.message, Message):
            await ask_input(
                callback.message,
                state,
                "Пришли слово или номер из списка, которое нужно удалить:",
                kb.cancel_only(),
                return_to="menu:words",
            )

    @router.callback_query(F.data == "words:reset")
    async def cb_reset(callback: CallbackQuery) -> None:
        user_id = callback.from_user.id
        settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
        settings.stop_words = list(DB_DEFAULT_STOP_WORDS)
        await ctx.db.save_user_settings(settings)
        await ui.answer_callback(callback, "Сброшено к стандартным")
        await ui.safe_edit(callback, ui.stop_words_text(settings.stop_words), kb.stop_words_menu())

    # ------------------------------------------------------------------ #
    @router.message(StopWordsStates.waiting_add, F.text)
    async def fsm_add(message: Message, state: FSMContext) -> None:
        raw = (message.text or "").strip()
        if not raw or raw.startswith("/"):
            return
        user = message.from_user
        if user is None:
            await state.clear()
            return
        settings = await ctx.db.get_user_settings(user.id, ctx.settings.default_check_interval)
        existing = {normalize_text(word) for word in settings.stop_words}
        candidates = [
            _clean_word(chunk) for chunk in raw.replace(";", ",").replace("\n", ",").split(",")
        ]
        added: list[str] = []
        for word in candidates:
            if not word or len(word) < 2 or word in existing:
                continue
            if len(settings.stop_words) >= MAX_STOP_WORDS:
                break
            settings.stop_words.append(word)
            existing.add(word)
            added.append(word)

        if added:
            await ctx.db.save_user_settings(settings)
        await consume_input(message, state)
        await state.clear()

        head = (
            f"✅ Добавлено: <b>{ui.esc(', '.join(added))}</b>\n\n"
            if added
            else "ℹ️ Новых слов не добавлено (уже были или слишком короткие).\n\n"
        )
        if len(settings.stop_words) >= MAX_STOP_WORDS:
            head += f"⚠️ Достигнут лимит {MAX_STOP_WORDS} слов.\n\n"
        await message.answer(
            head + ui.stop_words_text(settings.stop_words),
            reply_markup=kb.stop_words_menu(),
        )

    @router.message(StopWordsStates.waiting_remove, F.text)
    async def fsm_remove(message: Message, state: FSMContext) -> None:
        raw = (message.text or "").strip()
        if not raw or raw.startswith("/"):
            return
        user = message.from_user
        if user is None:
            await state.clear()
            return
        settings = await ctx.db.get_user_settings(user.id, ctx.settings.default_check_interval)
        words = list(settings.stop_words)
        removed: list[str] = []
        index = parse_int(raw)
        if index is not None and 1 <= index <= len(words):
            removed.append(words.pop(index - 1))
        else:
            targets = {
                _clean_word(chunk)
                for chunk in raw.replace(";", ",").split(",")
                if _clean_word(chunk)
            }
            for target in targets:
                if target in words:
                    words.remove(target)
                    removed.append(target)

        if removed:
            settings.stop_words = words
            await ctx.db.save_user_settings(settings)
        await consume_input(message, state)
        await state.clear()
        head = (
            f"✅ Удалено: <b>{ui.esc(', '.join(removed))}</b>\n\n"
            if removed
            else "ℹ️ Ничего не нашёл — проверь написание.\n\n"
        )
        await message.answer(head + ui.stop_words_text(words), reply_markup=kb.stop_words_menu())

    @router.message(Command("words"))
    async def cmd_words(message: Message) -> None:
        await show_stopwords(ctx, message)

    return router


def default_words_preview() -> str:
    """Отладочный хелпер: первые стандартные слова (для тестов)."""

    return ", ".join(DEFAULT_STOP_WORDS[:10])
