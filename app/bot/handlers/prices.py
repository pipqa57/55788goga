"""Таблица «💰 Цены по моделям»: просмотр, добавление, удаление правил."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards as kb
from app.bot import ui
from app.bot.context import BotContext, ask_input, consume_input
from app.bot.states import PriceRuleStates
from app.services.deal_analyzer import format_model_key, parse_price_rule_input
from app.utils.logging import get_logger

log = get_logger(__name__)


async def show_price_rules(ctx: BotContext, message: Message) -> None:
    if message.from_user is None:
        return
    rules = await ctx.db.list_model_rules(message.from_user.id)
    markup = kb.price_rules_list(rules) if rules else kb.price_rules_empty()
    await message.answer(ui.price_rules_text(rules), reply_markup=markup)


def build_router(ctx: BotContext) -> Router:
    router = Router(name="prices")

    @router.callback_query(F.data == "menu:prices")
    async def cb_list(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await ui.answer_callback(callback)
        rules = await ctx.db.list_model_rules(callback.from_user.id)
        markup = kb.price_rules_list(rules) if rules else kb.price_rules_empty()
        await ui.safe_edit(callback, ui.price_rules_text(rules), markup)

    @router.callback_query(F.data == "rules:add")
    async def cb_add(callback: CallbackQuery, state: FSMContext) -> None:
        await ui.answer_callback(callback)
        await state.set_state(PriceRuleStates.waiting_rule)
        await state.update_data({"return_to": "menu:prices"})
        if isinstance(callback.message, Message):
            await ask_input(
                callback.message,
                state,
                "💰 <b>Новое правило цены</b>\n\n"
                "Пришли в одном сообщении: <code>модель память цена</code>\n\n"
                "Примеры:\n"
                "<code>13 128 38000</code> → iPhone 13 128 ГБ до 38 000 ₽\n"
                "<code>15 pro max 256 95000</code>\n"
                "<code>14 128 = 45 000</code>\n"
                "<code>se 2020 64 12000</code>\n\n"
                "Объём памяти можно не указывать — правило применится ко всем версиям модели.",
                kb.cancel_only(),
                return_to="menu:prices",
            )

    @router.callback_query(F.data.regexp(r"^rules:del:\d+$"))
    async def cb_delete(callback: CallbackQuery) -> None:
        rule_id = int((callback.data or "").split(":")[2])
        deleted = await ctx.db.delete_model_rule(callback.from_user.id, rule_id)
        await ui.answer_callback(callback, "Правило удалено" if deleted else "Уже удалено")
        rules = await ctx.db.list_model_rules(callback.from_user.id)
        markup = kb.price_rules_list(rules) if rules else kb.price_rules_empty()
        await ui.safe_edit(callback, ui.price_rules_text(rules), markup)

    @router.message(PriceRuleStates.waiting_rule, F.text)
    async def fsm_add_rule(message: Message, state: FSMContext) -> None:
        raw = (message.text or "").strip()
        if not raw or raw.startswith("/"):
            return
        user = message.from_user
        if user is None:
            await state.clear()
            return
        try:
            model_key, price = parse_price_rule_input(raw)
        except ValueError as exc:
            await message.answer(
                f"⚠️ {ui.esc(str(exc))}\n\n"
                "Формат: <code>модель память цена</code>, например <code>13 128 38000</code>.",
                reply_markup=kb.cancel_only(),
            )
            return

        rule = await ctx.db.upsert_model_rule(user.id, model_key, price)
        await consume_input(message, state)
        await state.clear()
        rules = await ctx.db.list_model_rules(user.id)
        markup = kb.price_rules_list(rules) if rules else kb.price_rules_empty()
        await message.answer(
            f"✅ Правило сохранено:\n"
            f"<b>{ui.esc(format_model_key(rule.model_key))}</b> → до {ui.esc(ui.price_or_dash(rule.max_price))}\n\n"
            + ui.price_rules_text(rules),
            reply_markup=markup,
        )

    @router.message(Command("price"))
    async def cmd_price(message: Message) -> None:
        await show_price_rules(ctx, message)

    return router
