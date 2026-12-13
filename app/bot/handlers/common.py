"""/start, главное меню, помощь, навигация «назад» и обработчик «В ЧС»."""

from __future__ import annotations

from typing import Final

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards as kb
from app.bot import ui
from app.bot.context import MENU_BUTTONS, BotContext
from app.utils.logging import get_logger

log = get_logger(__name__)

HELP_COMMANDS: Final[str] = "/start /menu /help /status /add"


def build_router(ctx: BotContext) -> Router:
    router = Router(name="common")

    # ------------------------------------------------------------------ #
    @router.message(CommandStart())
    async def cmd_start(message: Message, state: FSMContext) -> None:
        await state.clear()
        user = message.from_user
        if user is None:
            return
        searches = await ctx.db.list_user_searches(user.id)
        await ctx.db.get_user_settings(user.id, ctx.settings.default_check_interval)
        if message.chat.type == "private":
            await message.answer(
                "Клавиатура быстрого доступа подключена 👇",
                reply_markup=kb.main_reply_keyboard(),
            )
        await message.answer(
            ui.menu_text(
                user.full_name or user.username or "друг",
                len(searches),
                sum(1 for search in searches if search.is_active),
            ),
            reply_markup=kb.main_menu(ctx.settings.access_is_restricted),
        )
        log.info("ui.start user_id=%s searches=%s", user.id, len(searches))

    @router.message(Command("menu"))
    @router.message(F.text.in_(MENU_BUTTONS))
    async def cmd_menu(message: Message, state: FSMContext) -> None:
        await state.clear()
        if message.from_user is None:
            return
        searches = await ctx.db.list_user_searches(message.from_user.id)
        await message.answer(
            ui.menu_text(
                message.from_user.full_name or "друг",
                len(searches),
                sum(1 for search in searches if search.is_active),
            ),
            reply_markup=kb.main_menu(ctx.settings.access_is_restricted),
        )

    @router.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        await message.answer(ui.help_text(), reply_markup=kb.help_back())

    @router.message(Command("cancel"))
    async def cmd_cancel(message: Message, state: FSMContext) -> None:
        current = await state.get_state()
        await state.clear()
        suffix = f"\n\nОтменил шаг <code>{ui.esc(current)}</code>." if current else ""
        await message.answer(
            f"Ок, вернулся в меню.{suffix}",
            reply_markup=kb.main_menu(ctx.settings.access_is_restricted),
        )

    # ------------------------------------------------------------------ #
    @router.callback_query(F.data == "menu:main")
    async def cb_main(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback)
        user = callback.from_user
        searches = await ctx.db.list_user_searches(user.id)
        await ui.safe_edit(
            callback,
            ui.menu_text(
                user.full_name or "друг",
                len(searches),
                sum(1 for search in searches if search.is_active),
            ),
            kb.main_menu(ctx.settings.access_is_restricted),
        )

    @router.callback_query(F.data == "menu:help")
    async def cb_help(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback)
        await ui.safe_edit(callback, ui.help_text(), kb.help_back())

    @router.callback_query(F.data == "menu:url_help")
    async def cb_url_help(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback)
        await ui.safe_edit(callback, ui.url_help_text(), kb.url_help())

    @router.callback_query(F.data == "noop")
    async def cb_noop(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback, "Кнопка недоступна для этого объявления")

    @router.callback_query(F.data == "bl:noop")
    async def cb_bl_noop(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback, "Оставил как есть 👌")

    # ------------------------------------------------------------------ #
    @router.callback_query(F.data.startswith("bl:del:"))
    async def cb_blacklist_delete(callback: CallbackQuery) -> None:
        raw = (callback.data or "").split(":", 2)
        try:
            entry_id = int(raw[2])
        except (IndexError, ValueError):
            await ui.answer_callback(callback, "Некорректная запись")
            return
        deleted = await ctx.db.delete_blacklist(callback.from_user.id, entry_id)
        await ui.answer_callback(callback, "Удалено" if deleted else "Уже нет в списке")
        entries = await ctx.db.list_blacklist(callback.from_user.id)
        await ui.safe_edit(callback, ui.blacklist_text(entries), kb.blacklist_menu(entries))

    @router.callback_query(
        F.data.startswith("bl:m:") | F.data.startswith("bl:s:") | F.data.startswith("bl:both:")
    )
    async def cb_blacklist_add(callback: CallbackQuery) -> None:
        # Формат: bl:<m|s|both>:<search_id>:<value>
        _, kind, search_id_raw, value = (callback.data or "").split(":", 3)
        try:
            search_id = int(search_id_raw)
        except ValueError:
            await ui.answer_callback(callback, "Некорректные данные")
            return
        user_id = callback.from_user.id
        added: list[str] = []
        if kind == "m" and value and value != "-":
            await ctx.db.add_blacklist(user_id, model_key=value, comment="из карточки объявления")
            added.append("модель")
        elif kind == "s" and value and value != "-":
            await ctx.db.add_blacklist(user_id, seller_key=value, comment="из карточки объявления")
            added.append("продавец")
        elif kind == "both" and value and value != "-":
            await ctx.db.add_blacklist(user_id, model_key=value, comment="из карточки")
            added.append("модель")
        if not added:
            await ui.answer_callback(callback, "Нечего скрывать")
            return
        log.info(
            "blacklist.added user_id=%s search_id=%s kind=%s value=%s",
            user_id,
            search_id,
            kind,
            value,
        )
        await ui.answer_callback(callback, f"Скрыл: {', '.join(added)}")
        if isinstance(callback.message, Message):
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except Exception as exc:  # noqa: BLE001
                log.debug("ui.markup_remove_failed error=%s", exc)
        entries = await ctx.db.list_blacklist(user_id)
        await ui.safe_send(
            callback.bot,
            user_id,
            "🗑 <b>Чёрный список обновлён</b>\n\n" + ui.blacklist_text(entries),
            kb.blacklist_menu(entries),
        )

    @router.callback_query(F.data == "menu:blacklist")
    async def cb_blacklist(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback)
        entries = await ctx.db.list_blacklist(callback.from_user.id)
        await ui.safe_edit(callback, ui.blacklist_text(entries), kb.blacklist_menu(entries))

    # ------------------------------------------------------------------ #
    @router.message(F.text.in_({"🔍 Поиски"}))
    async def reply_searches(message: Message) -> None:
        from app.bot.handlers.searches import show_search_list

        await show_search_list(ctx, message)

    @router.message(F.text.in_({"➕ Добавить"}))
    async def reply_add(message: Message, state: FSMContext) -> None:
        from app.bot.handlers.searches import start_add_wizard

        await start_add_wizard(ctx, message, state)

    @router.message(F.text.in_({"⚙️ Настройки"}))
    async def reply_settings(message: Message) -> None:
        from app.bot.handlers.settings import show_settings

        await show_settings(ctx, message)

    @router.message(F.text.in_({"📊 Статус"}))
    async def reply_status(message: Message) -> None:
        from app.bot.handlers.settings import show_status

        await show_status(ctx, message)

    return router


async def notify_admin(ctx: BotContext, text: str) -> None:
    """Служебное сообщение всем админам (используется при старте)."""

    for admin_id in ctx.settings.admin_ids:
        await ui.safe_send(ctx.bot, admin_id, text)
