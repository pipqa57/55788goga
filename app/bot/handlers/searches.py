"""Поиски: список, карточка, FSM-мастер добавления, редактирование, привязка чата."""

from __future__ import annotations

from typing import Final

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards as kb
from app.bot import ui
from app.bot.context import BotContext, ask_input, consume_input, parse_chat_id, parse_int
from app.bot.handlers import prices as prices_handlers
from app.bot.states import AddSearchStates, SearchEditStates
from app.models import SearchTask, normalize_avito_url
from app.utils.logging import get_logger

log = get_logger(__name__)

MAX_SEARCHES_PER_USER: Final[int] = 30
TITLE_MAX: Final[int] = 120
PRICE_MIN: Final[int] = 1_000
PRICE_MAX: Final[int] = 10_000_000


# --------------------------------------------------------------------------- #
#                          Общие экраны (message-based)                       #
# --------------------------------------------------------------------------- #


async def show_search_list(ctx: BotContext, message: Message) -> None:
    if message.from_user is None:
        return
    searches = await ctx.db.list_user_searches(message.from_user.id)
    text = ui.searches_list_text(searches)
    markup = kb.searches_list(searches) if searches else kb.searches_empty()
    await message.answer(text, reply_markup=markup)


async def show_search_card(
    ctx: BotContext,
    event: CallbackQuery | Message,
    search: SearchTask,
) -> None:
    if search.id is None:
        return
    running = ctx.worker.is_search_running(search.id)
    text = ui.search_card_text(search, running, ctx.worker.next_run_at(search.id))
    markup = kb.search_card(search, running)
    await ui.safe_edit(event, text, markup)


# --------------------------------------------------------------------------- #
#                              Мастер добавления                              #
# --------------------------------------------------------------------------- #


async def start_add_wizard(ctx: BotContext, message: Message, state: FSMContext) -> None:
    if message.from_user is None:
        return
    count = await ctx.db.count_user_searches(message.from_user.id)
    if count >= MAX_SEARCHES_PER_USER:
        await message.answer(
            f"⚠️ Достигнут лимит {MAX_SEARCHES_PER_USER} поисков. Удали неактуальные в «🔍 Мои поиски».",
            reply_markup=kb.back_to_menu(),
        )
        return
    await state.set_state(AddSearchStates.waiting_url)
    await state.update_data({"max_price": None, "discount_pct": ctx.settings.default_discount_pct})
    await message.answer(
        "➕ <b>Новый поиск</b> — шаг 1 из 3\n\n"
        "Пришли ссылку на результаты поиска Avito.\n\n"
        "<i>Например:</i>\n"
        f"<code>{ui.esc(ui.URL_HINT_TEXT)}</code>",
        reply_markup=kb.add_search_step("url"),
    )


def build_router(ctx: BotContext) -> Router:
    router = Router(name="searches")

    # ------------------------------------------------------------------ #
    #                            Список поисков                          #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data == "menu:searches")
    async def cb_list(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback)
        searches = await ctx.db.list_user_searches(callback.from_user.id)
        text = ui.searches_list_text(searches)
        markup = kb.searches_list(searches) if searches else kb.searches_empty()
        await ui.safe_edit(callback, text, markup)

    @router.callback_query(F.data == "menu:add")
    async def cb_add(callback: CallbackQuery, state: FSMContext) -> None:
        await ui.answer_callback(callback)
        if isinstance(callback.message, Message):
            await start_add_wizard(ctx, callback.message, state)

    # ------------------------------------------------------------------ #
    #                              Карточка                              #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data.regexp(r"^search:\d+$"))
    async def cb_card(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        search_id = int((callback.data or "search:0").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ui.answer_callback(callback)
        await show_search_card(ctx, callback, search)

    @router.callback_query(F.data.regexp(r"^search:\d+:toggle$"))
    async def cb_toggle(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        new_state = not search.is_active
        await ctx.db.set_search_active(search_id, new_state)
        if new_state:
            await ctx.worker.force_reschedule(search_id, 0)
        else:
            await ctx.worker.drop_search(search_id)
        await ui.answer_callback(callback, "▶️ Включён" if new_state else "⏸ На паузе")
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await show_search_card(ctx, callback, refreshed)

    @router.callback_query(F.data.regexp(r"^search:\d+:private$"))
    async def cb_toggle_private(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ctx.db.update_search(search_id, only_private=not search.only_private)
        await ui.answer_callback(
            callback, "Только частные: ВКЛ" if not search.only_private else "Только частные: ВЫКЛ"
        )
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await show_search_card(ctx, callback, refreshed)

    # ------------------------------------------------------------------ #
    #                          Максимальная цена                         #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data.regexp(r"^search:\d+:price$"))
    async def cb_price(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ui.answer_callback(callback)
        current = ui.price_or_dash(search.max_price)
        await ui.safe_edit(
            callback,
            f"💵 <b>Максимальная цена</b>\n\nСейчас: <b>{ui.esc(current)}</b>\n\n"
            "Нажми «Ввести сумму» и пришли число, например <code>38000</code> или <code>38 000</code>.",
            kb.price_edit_choice(search_id, search.max_price),
        )

    @router.callback_query(F.data.regexp(r"^search:\d+:price_manual$"))
    async def cb_price_manual(callback: CallbackQuery, state: FSMContext) -> None:
        search_id = int((callback.data or "").split(":")[1])
        await ui.answer_callback(callback)
        await state.set_state(SearchEditStates.waiting_max_price)
        await state.update_data({"search_id": search_id, "return_to": f"search:{search_id}"})
        if isinstance(callback.message, Message):
            await ask_input(
                callback.message,
                state,
                "Пришли максимальную цену числом (например <code>38000</code>):",
                kb.cancel_only(),
                return_to=f"search:{search_id}",
            )

    @router.callback_query(F.data.regexp(r"^search:\d+:price_clear$"))
    async def cb_price_clear(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ctx.db.update_search(search_id, max_price=None)
        await ui.answer_callback(callback, "Лимит снят")
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await show_search_card(ctx, callback, refreshed)

    # ------------------------------------------------------------------ #
    #                            % от рынка                              #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data.regexp(r"^search:\d+:discount$"))
    async def cb_discount(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ui.answer_callback(callback)
        await ui.safe_edit(
            callback,
            "📉 <b>Скидка от рынка</b>\n\n"
            f"Сейчас: <b>{search.discount_pct:.0f}%</b>\n\n"
            "Объявление считается выгодным, если его цена ниже медианы текущей выдачи "
            "минимум на указанный процент.",
            kb.discount_choice(search_id, search.discount_pct),
        )

    @router.callback_query(F.data.regexp(r"^search:\d+:discount_set:\d+$"))
    async def cb_discount_set(callback: CallbackQuery) -> None:
        parts = (callback.data or "").split(":")
        search_id, value = int(parts[1]), float(parts[3])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ctx.db.update_search(search_id, discount_pct=value)
        await ui.answer_callback(callback, f"Скидка от рынка: {value:.0f}%")
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await show_search_card(ctx, callback, refreshed)

    @router.callback_query(F.data.regexp(r"^search:\d+:discount_manual$"))
    async def cb_discount_manual(callback: CallbackQuery, state: FSMContext) -> None:
        search_id = int((callback.data or "").split(":")[1])
        await ui.answer_callback(callback)
        await state.set_state(SearchEditStates.waiting_discount)
        await state.update_data({"search_id": search_id, "return_to": f"search:{search_id}"})
        if isinstance(callback.message, Message):
            await ask_input(
                callback.message,
                state,
                "Пришли процент от 0 до 90 (например <code>15</code>):",
                kb.cancel_only(),
                return_to=f"search:{search_id}",
            )

    # ------------------------------------------------------------------ #
    #                            Мин. рейтинг                            #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data.regexp(r"^search:\d+:rating$"))
    async def cb_rating(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ui.answer_callback(callback)
        await ui.safe_edit(
            callback,
            "⭐ <b>Минимальный рейтинг продавца</b>\n\n"
            "У новых частников рейтинга может не быть — такие объявления не отбрасываются.",
            kb.rating_choice(search_id, search.min_rating),
        )

    @router.callback_query(F.data.regexp(r"^search:\d+:rating_set:(any|40|45|48)$"))
    async def cb_rating_set(callback: CallbackQuery) -> None:
        parts = (callback.data or "").split(":")
        search_id = int(parts[1])
        code = parts[3]
        mapping: dict[str, float | None] = {"any": None, "40": 4.0, "45": 4.5, "48": 4.8}
        value = mapping.get(code)
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ctx.db.update_search(search_id, min_rating=value)
        await ui.answer_callback(callback, "Рейтинг обновлён")
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await show_search_card(ctx, callback, refreshed)

    # ------------------------------------------------------------------ #
    #                         Привязка группы/канала                     #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data.regexp(r"^search:\d+:chat$"))
    async def cb_chat(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ui.answer_callback(callback)
        current = (
            f"<code>{search.target_chat_id}</code>" if search.target_chat_id else "личные сообщения"
        )
        await ui.safe_edit(
            callback,
            "📎 <b>Куда присылать уведомления</b>\n\n"
            f"Сейчас: <b>{current}</b>\n\n"
            "Вариант 1 — пришли <code>chat_id</code> числом "
            "(например <code>-1001234567890</code>).\n"
            "Вариант 2 — перешли любое сообщение из нужной группы/канала.\n\n"
            "⚠️ Бот должен быть добавлен в чат администратором, иначе Telegram вернёт 403.",
            kb.confirm_unbind(search_id),
        )

    @router.callback_query(F.data.regexp(r"^search:\d+:chat_manual$"))
    async def cb_chat_manual(callback: CallbackQuery, state: FSMContext) -> None:
        search_id = int((callback.data or "").split(":")[1])
        await ui.answer_callback(callback)
        await state.set_state(SearchEditStates.waiting_chat_id)
        await state.update_data({"search_id": search_id, "return_to": f"search:{search_id}"})
        if isinstance(callback.message, Message):
            await ask_input(
                callback.message,
                state,
                "Пришли <code>chat_id</code> или перешли сообщение из группы/канала.\n"
                "Узнать id можно через @username_to_id_bot или пересылкой.",
                kb.cancel_only(),
                return_to=f"search:{search_id}",
            )

    @router.callback_query(F.data.regexp(r"^search:\d+:chat_clear$"))
    async def cb_chat_clear(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ctx.db.update_search(search_id, target_chat_id=None)
        await ui.answer_callback(callback, "Группа отвязана")
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await show_search_card(ctx, callback, refreshed)

    # ------------------------------------------------------------------ #
    #                        Прогон и превью                             #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data.regexp(r"^search:\d+:run$"))
    async def cb_run(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        if ctx.worker.is_search_running(search_id):
            await ui.answer_callback(callback, "Уже выполняется ⏳", alert=True)
            return
        await ui.answer_callback(callback, "Запускаю…")
        await ui.safe_edit(
            callback,
            f"🚀 <b>Прогоняю поиск</b>: {ui.esc(search.title)}\n\nЭто может занять до минуты.",
            kb.back_to_menu(),
        )
        try:
            result = await ctx.worker.run_search_now(search, notify=True)
        except RuntimeError as exc:
            await ui.safe_send(
                callback.bot, callback.from_user.id, ui.error_text(str(exc)), kb.back_to_menu()
            )
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("ui.run_failed search_id=%s error=%s", search_id, exc)
            await ui.safe_send(
                callback.bot,
                callback.from_user.id,
                ui.error_text("Не удалось прогнать поиск"),
                kb.back_to_menu(),
            )
            return

        summary = [
            "✅ <b>Прогон завершён</b>",
            "",
            f"Объявлений получено: <b>{result.fetched}</b>",
            f"Новых: <b>{result.fresh}</b>",
            f"Выгодных: <b>{result.deals}</b>",
            f"Уведомлений отправлено: <b>{result.notified}</b>",
        ]
        if result.captcha:
            summary.append("\n⚠️ Avito отдал капчу/блокировку — попробуй позже или добавь прокси.")
        if result.errors:
            summary.append(f"\n⚠️ Ошибок: <b>{result.errors}</b>")
        refreshed = await ctx.db.get_search(search_id)
        markup = kb.search_card(refreshed) if refreshed is not None else kb.back_to_menu()
        await ui.safe_edit(callback, "\n".join(summary), markup)

    @router.callback_query(F.data.regexp(r"^search:\d+:preview$"))
    async def cb_preview(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ui.answer_callback(callback, "Собираю топ-3…")
        try:
            sent = await ctx.worker.send_initial_preview(search, limit=3)
        except Exception as exc:  # noqa: BLE001
            log.warning("ui.preview_failed search_id=%s error=%s", search_id, exc)
            await ui.safe_edit(
                callback,
                "⚠️ Не удалось получить выдачу. Проверь ссылку и попробуй позже.",
                kb.search_card(search, ctx.worker.is_search_running(search_id)),
            )
            return
        await ui.safe_edit(
            callback,
            f"✅ Отправил лучших предложений: <b>{sent}</b>\n"
            "Если ничего не пришло — сейчас нет объявлений, проходящих фильтры.",
            kb.search_card(search, ctx.worker.is_search_running(search_id)),
        )

    # ------------------------------------------------------------------ #
    #                              Удаление                              #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data.regexp(r"^search:\d+:del$"))
    async def cb_delete(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Поиск не найден", alert=True)
            return
        await ui.answer_callback(callback)
        await ui.safe_edit(
            callback,
            f"🧨 Удалить поиск «{ui.esc(search.title)}»?\n\n"
            "История просмотренных объявлений по нему тоже удалится. Действие необратимо.",
            kb.confirm_delete(search_id),
        )

    @router.callback_query(F.data.regexp(r"^search:\d+:del_yes$"))
    async def cb_delete_yes(callback: CallbackQuery) -> None:
        search_id = int((callback.data or "").split(":")[1])
        search = await ctx.db.get_user_search(callback.from_user.id, search_id)
        if search is None:
            await ui.answer_callback(callback, "Уже удалён", alert=True)
            return
        await ctx.worker.drop_search(search_id)
        await ctx.db.delete_search(search_id)
        await ui.answer_callback(callback, "Удалено")
        searches = await ctx.db.list_user_searches(callback.from_user.id)
        markup = kb.searches_list(searches) if searches else kb.searches_empty()
        await ui.safe_edit(callback, ui.searches_list_text(searches), markup)

    # ------------------------------------------------------------------ #
    #                     FSM: мастер добавления (шаг 1)                 #
    # ------------------------------------------------------------------ #
    @router.message(AddSearchStates.waiting_url, F.text)
    async def wizard_url(message: Message, state: FSMContext) -> None:
        raw = (message.text or "").strip()
        if raw.startswith("/"):
            return
        try:
            normalized = normalize_avito_url(raw)
        except ValueError as exc:
            await message.answer(
                f"⚠️ {ui.esc(str(exc))}\n\n"
                "Пришли ссылку на <b>результаты поиска</b>, например:\n"
                f"<code>{ui.esc(ui.URL_HINT_TEXT)}</code>",
                reply_markup=kb.add_search_step("url"),
            )
            return
        if not _looks_like_search_url(normalized):
            await message.answer(
                "⚠️ Похоже, это ссылка на конкретное объявление или профиль.\n"
                "Нужна ссылка на <b>страницу результатов поиска</b>.",
                reply_markup=kb.add_search_step("url"),
            )
            return

        await state.update_data({"url": normalized})
        await state.set_state(AddSearchStates.waiting_title)
        await consume_input(message, state)
        examples = _suggest_title(normalized)
        await message.answer(
            "📝 Шаг 2 из 3 — <b>название поиска</b>\n\n"
            "Оно нужно только для удобства (например «Москва iPhone 13-15»).\n\n"
            f"Подсказка: <i>{ui.esc(examples)}</i>",
            reply_markup=kb.add_search_step("title"),
        )

    @router.message(AddSearchStates.waiting_title, F.text)
    async def wizard_title(message: Message, state: FSMContext) -> None:
        title = " ".join((message.text or "").split())
        if not title or len(title) > TITLE_MAX:
            await message.answer(
                f"⚠️ Название должно быть от 1 до {TITLE_MAX} символов. Пришли ещё раз:",
                reply_markup=kb.add_search_step("title"),
            )
            return
        await state.update_data({"title": title})
        await state.set_state(AddSearchStates.waiting_max_price)
        await consume_input(message, state)
        await message.answer(
            "💵 Шаг 3 из 3 — <b>максимальная цена</b>\n\n"
            "Пришли сумму числом (например <code>38000</code>) или нажми «Пропустить» — "
            "тогда буду ориентироваться на таблицу моделей и % от рынка.",
            reply_markup=kb.add_search_step("price"),
        )

    @router.message(AddSearchStates.waiting_max_price, F.text)
    async def wizard_price(message: Message, state: FSMContext) -> None:
        value = parse_int(message.text or "")
        if value is None or not PRICE_MIN <= value <= PRICE_MAX:
            await message.answer(
                f"⚠️ Нужна сумма от {PRICE_MIN:,} до {PRICE_MAX:,} ₽ (без букв). "
                "Или нажми «Пропустить».".replace(",", " "),
                reply_markup=kb.add_search_step("price"),
            )
            return
        await _finish_wizard(ctx, message, state, value)

    @router.callback_query(AddSearchStates.waiting_title, F.data == "add:auto_title")
    async def wizard_auto_title(callback: CallbackQuery, state: FSMContext) -> None:
        data = await state.get_data()
        url = str(data.get("url") or "")
        title = _suggest_title(url)
        await state.update_data({"title": title})
        await state.set_state(AddSearchStates.waiting_max_price)
        await ui.answer_callback(callback, "Название подставлено")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                f"📝 Название: <b>{ui.esc(title)}</b>\n\n"
                "💵 Шаг 3 из 3 — <b>максимальная цена</b>\n\n"
                "Пришли сумму числом или нажми «Пропустить».",
                reply_markup=kb.add_search_step("price"),
            )

    @router.callback_query(AddSearchStates.waiting_max_price, F.data == "add:skip_price")
    async def wizard_skip_price(callback: CallbackQuery, state: FSMContext) -> None:
        await ui.answer_callback(callback)
        if isinstance(callback.message, Message):
            await _finish_wizard(ctx, callback.message, state, None)

    @router.callback_query(F.data == "add:cancel")
    async def wizard_cancel(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await ui.answer_callback(callback, "Отменено")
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

    # ------------------------------------------------------------------ #
    #              FSM: редактирование цены/скидки/чата                  #
    # ------------------------------------------------------------------ #
    @router.message(SearchEditStates.waiting_max_price, F.text)
    async def edit_price(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        search_id = int(data.get("search_id") or 0)
        value = parse_int(message.text or "")
        if value is None or not PRICE_MIN <= value <= PRICE_MAX:
            await message.answer("⚠️ Нужна сумма от 1 000 до 10 000 000 ₽. Попробуй ещё раз:")
            return
        search = await ctx.db.get_user_search(
            message.from_user.id if message.from_user else 0, search_id
        )
        if search is None:
            await state.clear()
            await message.answer("⚠️ Поиск не найден", reply_markup=kb.back_to_menu())
            return
        await ctx.db.update_search(search_id, max_price=value)
        await consume_input(message, state)
        await state.clear()
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await message.answer(
                ui.search_card_text(refreshed, ctx.worker.is_search_running(search_id)),
                reply_markup=kb.search_card(refreshed),
            )

    @router.message(SearchEditStates.waiting_discount, F.text)
    async def edit_discount(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        search_id = int(data.get("search_id") or 0)
        raw = (message.text or "").replace("%", "").replace(",", ".").strip()
        try:
            value = float(raw)
        except ValueError:
            await message.answer("⚠️ Пришли число от 0 до 90, например <code>15</code>:")
            return
        if not 0 <= value <= 90:
            await message.answer("⚠️ Процент должен быть от 0 до 90. Попробуй ещё раз:")
            return
        search = await ctx.db.get_user_search(
            message.from_user.id if message.from_user else 0, search_id
        )
        if search is None:
            await state.clear()
            await message.answer("⚠️ Поиск не найден", reply_markup=kb.back_to_menu())
            return
        await ctx.db.update_search(search_id, discount_pct=value)
        await consume_input(message, state)
        await state.clear()
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await message.answer(
                ui.search_card_text(refreshed, ctx.worker.is_search_running(search_id)),
                reply_markup=kb.search_card(refreshed),
            )

    @router.message(SearchEditStates.waiting_chat_id)
    async def edit_chat(message: Message, state: FSMContext) -> None:
        data = await state.get_data()
        search_id = int(data.get("search_id") or 0)
        user_id = message.from_user.id if message.from_user else 0
        search = await ctx.db.get_user_search(user_id, search_id)
        if search is None:
            await state.clear()
            await message.answer("⚠️ Поиск не найден", reply_markup=kb.back_to_menu())
            return

        chat_id: int | None = None
        chat_title = ""
        if message.forward_origin is not None:
            origin = message.forward_origin
            source_chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
            if source_chat is not None:
                chat_id = int(source_chat.id)
                chat_title = str(getattr(source_chat, "title", "") or source_chat.type)
        if chat_id is None:
            chat_id = parse_chat_id(message.text or "")
            chat_title = "введён вручную"

        if chat_id is None:
            await message.answer(
                "⚠️ Не понял chat_id. Пришли число вида <code>-1001234567890</code> "
                "или перешли сообщение из группы/канала.",
                reply_markup=kb.cancel_only(),
            )
            return

        warning = ""
        try:
            chat = await ctx.bot.get_chat(chat_id)
            chat_title = str(chat.title or chat.full_name or chat.type)
            await ctx.db.remember_chat(chat_id, chat_title, str(chat.type))
        except Exception as exc:  # noqa: BLE001
            warning = (
                "\n\n⚠️ Не смог прочитать чат (бот не добавлен?). "
                f"<code>{ui.esc(type(exc).__name__)}</code>"
            )

        await ctx.db.update_search(search_id, target_chat_id=chat_id)
        await consume_input(message, state)
        await state.clear()
        refreshed = await ctx.db.get_search(search_id)
        prefix = f"📎 Привязал чат <b>{ui.esc(chat_title)}</b> (<code>{chat_id}</code>)"
        if refreshed is not None:
            await message.answer(
                f"{prefix}{warning}\n\n"
                + ui.search_card_text(refreshed, ctx.worker.is_search_running(search_id)),
                reply_markup=kb.search_card(refreshed),
            )
        else:
            await message.answer(f"{prefix}{warning}", reply_markup=kb.back_to_menu())

    # ------------------------------------------------------------------ #
    #                           Команды                                  #
    # ------------------------------------------------------------------ #
    @router.message(Command("add"))
    async def cmd_add(message: Message, state: FSMContext) -> None:
        await start_add_wizard(ctx, message, state)

    @router.message(Command("searches"))
    async def cmd_searches(message: Message) -> None:
        await show_search_list(ctx, message)

    @router.message(Command("rules"))
    async def cmd_rules(message: Message) -> None:
        await prices_handlers.show_price_rules(ctx, message)

    return router


# --------------------------------------------------------------------------- #
#                              Вспомогательное                                #
# --------------------------------------------------------------------------- #


async def _finish_wizard(
    ctx: BotContext,
    message: Message,
    state: FSMContext,
    max_price: int | None,
) -> None:
    """Создаёт поиск и делает первый прогон (без спама)."""

    data = await state.get_data()
    user = message.from_user
    if user is None:
        await state.clear()
        return
    url = str(data.get("url") or "")
    title = str(data.get("title") or _suggest_title(url))
    if not url:
        await state.clear()
        await message.answer(
            "⚠️ Ссылка потерялась. Начни заново: /add", reply_markup=kb.back_to_menu()
        )
        return

    try:
        task = SearchTask(
            user_id=user.id,
            title=title,
            url=url,
            max_price=max_price,
            discount_pct=float(data.get("discount_pct") or ctx.settings.default_discount_pct),
        )
    except ValueError as exc:
        await state.clear()
        await message.answer(f"⚠️ {ui.esc(str(exc))}", reply_markup=kb.back_to_menu())
        return

    settings = await ctx.db.get_user_settings(user.id, ctx.settings.default_check_interval)
    task.min_rating = settings.min_rating

    search_id = await ctx.db.add_search(task)
    await consume_input(message, state)
    await state.clear()
    task.id = search_id

    progress = await message.answer(
        "✅ <b>Поиск создан!</b>\n\n"
        f"🔍 {ui.esc(task.title)}\n"
        f"💵 Лимит: <b>{ui.esc(ui.price_or_dash(task.max_price))}</b>\n"
        f"📉 Скидка от рынка: <b>{task.discount_pct:.0f}%</b>\n\n"
        "Сохраняю текущие объявления, чтобы не спамить старыми. Это первый прогон…",
        reply_markup=kb.back_to_menu(),
    )

    try:
        result = await ctx.worker.run_search_now(task, notify=True)
    except Exception as exc:  # noqa: BLE001
        log.exception("ui.first_run_failed search_id=%s error=%s", search_id, exc)
        refreshed = await ctx.db.get_search(search_id)
        if refreshed is not None:
            await message.answer(
                "⚠️ Первый прогон не удался, но поиск сохранён. "
                "Попробую позже автоматически.\n\n" + ui.search_card_text(refreshed),
                reply_markup=kb.search_card(refreshed),
            )
        else:
            await message.answer("⚠️ Первый прогон не удался.", reply_markup=kb.back_to_menu())
        return

    refreshed = await ctx.db.get_search(search_id)
    summary = f"✅ Первый прогон: получено <b>{result.fetched}</b> объявлений."
    if result.captcha:
        summary = "⚠️ Avito ответил капчей. Поиск сохранён, попробую позже автоматически."
    elif result.fetched == 0:
        summary = (
            "⚠️ Выдача пуста или не распознана — проверь ссылку (нужна страница результатов поиска)."
        )
    card = (
        ui.search_card_text(refreshed, False, ctx.worker.next_run_at(search_id))
        if refreshed is not None
        else ""
    )
    markups = kb.search_card(refreshed) if refreshed is not None else kb.back_to_menu()
    try:
        await progress.edit_text(f"{summary}\n\n{card}", reply_markup=markups)
    except Exception as exc:  # noqa: BLE001 - если не вышло, отправим новым сообщением
        log.debug("ui.progress_edit_failed error=%s", exc)
        await message.answer(f"{summary}\n\n{card}", reply_markup=markups)


def _looks_like_search_url(url: str) -> bool:
    """Отсекает ссылки на конкретные объявления и профили."""

    path = url.split("?", maxsplit=1)[0].rstrip("/")
    tail = path.rsplit("/", 1)[-1]
    if tail.isdigit():
        return False
    if "_" in tail and tail.rsplit("_", 1)[-1].isdigit():
        return False
    return not any(marker in path for marker in ("/user/", "/brands/"))


def _suggest_title(url: str) -> str:
    """Строит читаемое название из URL поиска."""

    from urllib.parse import unquote, urlparse

    parsed = urlparse(url)
    parts = [chunk for chunk in parsed.path.split("/") if chunk and chunk != "www.avito.ru"]
    city = parts[0] if parts else ""
    city_map = {
        "moskva": "Москва",
        "sankt-peterburg": "Санкт-Петербург",
        "novosibirsk": "Новосибирск",
        "ekaterinburg": "Екатеринбург",
        "kazan": "Казань",
        "rossiya": "Россия",
        "spb": "Санкт-Петербург",
    }
    city_label = city_map.get(
        city.lower(), unquote(city).replace("-", " ").title() if city else "Avito"
    )
    category = parts[1] if len(parts) > 1 else ""
    category_map = {
        "telefony": "телефоны",
        "mobilnye_telefony": "телефоны",
        "apple": "Apple",
    }
    category_label = category_map.get(category.lower(), category.replace("_", " "))
    title = f"{city_label} — {category_label}".strip(" —")
    if "iphone" not in title.lower():
        title = f"{title} iPhone"
    return title[:TITLE_MAX]
