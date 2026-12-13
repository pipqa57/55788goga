"""«⚙️ Настройки парсера»: интервал, рейтинг, падение цены, прокси, статус воркера."""

from __future__ import annotations

import asyncio
from typing import Any, Final

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot import keyboards as kb
from app.bot import ui
from app.bot.context import BotContext, ask_input, consume_input
from app.bot.states import SettingsStates
from app.config import SUPPORTED_PROXY_SCHEMES, normalize_proxy
from app.services.worker import ClientStats, WorkerDiagnostics
from app.storage.db import WorkerStats
from app.utils.logging import get_logger

log = get_logger(__name__)

ALLOWED_INTERVALS: Final[frozenset[int]] = frozenset({30, 60, 180, 300, 900})
RATING_MAP: Final[dict[str, float | None]] = {
    "any": None,
    "40": 4.0,
    "45": 4.5,
    "48": 4.8,
}


# --------------------------------------------------------------------------- #
#                          Общие экраны                                      #
# --------------------------------------------------------------------------- #


async def _render_settings(ctx: BotContext, user_id: int) -> tuple[str, object]:
    settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
    rules = await ctx.db.list_model_rules(user_id)
    proxies = settings.proxy_pool or ctx.settings.proxy_list
    text = ui.settings_text(settings, len(proxies), len(rules))
    markup = kb.settings_menu(
        interval=settings.check_interval_sec,
        min_rating=settings.min_rating,
        notify_drop=settings.notify_price_drop,
        proxies_count=len(proxies),
    )
    return text, markup


async def show_settings(ctx: BotContext, message: Message) -> None:
    if message.from_user is None:
        return
    text, markup = await _render_settings(ctx, message.from_user.id)
    await message.answer(text, reply_markup=markup)  # type: ignore[arg-type]


def _format_stats(stats: WorkerDiagnostics) -> str:
    db_stats: WorkerStats | None = stats.get("db")
    client: ClientStats = stats.get("client") or {
        "requests_total": 0,
        "requests_failed": 0,
        "captcha_total": 0,
        "proxies": [],
    }
    lines = ["📊 <b>Статус воркера</b>", ""]
    lines.append(f"🟢 Работает: <b>{'да' if stats.get('running') else 'нет'}</b>")
    started = stats.get("started_at")
    if started is not None:
        lines.append(f"🕒 Запущен: <b>{ui.esc(ui.fmt_dt(started))}</b>")
    lines.append(f"🔄 Циклов планировщика: <b>{stats.get('cycles', 0)}</b>")
    lines.append(f"📬 Очередь уведомлений: <b>{stats.get('queue_size', 0)}</b>")
    lines.append(f"📨 Отправлено уведомлений: <b>{stats.get('notified_total', 0)}</b>")
    if db_stats is not None:
        lines.extend(
            [
                "",
                "🗄 <b>База данных</b>",
                f"• Поисков: <b>{db_stats.total_searches}</b> (активных {db_stats.active_searches})",
                f"• Объявлений в истории: <b>{db_stats.seen_items}</b>",
                f"• Записей в ЧС: <b>{db_stats.blacklist_entries}</b>",
                f"• Пользователей: <b>{db_stats.users}</b>",
                f"• Прогонов: <b>{db_stats.total_runs}</b> (найдено {db_stats.total_found})",
                f"• Ошибок: <b>{db_stats.error_count}</b> · капч: <b>{db_stats.captcha_count}</b>",
                f"• Последний прогон: <b>{ui.esc(ui.fmt_dt(db_stats.last_run_at))}</b>",
                f"• Последний успешный: <b>{ui.esc(ui.fmt_dt(db_stats.last_success_at))}</b>",
            ]
        )
        if db_stats.last_error:
            lines.append(f"• Последняя ошибка: <code>{ui.esc(db_stats.last_error[:160])}</code>")
    lines.extend(
        [
            "",
            "🌐 <b>Avito-клиент</b>",
            f"• Запросов: <b>{client.get('requests_total', 0)}</b> "
            f"(ошибок {client.get('requests_failed', 0)})",
            f"• Капч/403: <b>{client.get('captcha_total', 0)}</b>",
        ]
    )
    proxies: list[dict[str, Any]] = list(client.get("proxies") or [])
    if proxies:
        available = sum(1 for item in proxies if item.get("available"))
        lines.append(f"• Прокси: <b>{available}/{len(proxies)}</b> доступны")
    else:
        lines.append("• Прокси: <b>не используются</b> (прямые запросы)")
    per_search = db_stats.per_search if db_stats is not None else []
    if per_search:
        lines.extend(["", "🔍 <b>По поискам</b>"])
        for row in per_search[:10]:
            icon = "🟢" if row["is_active"] else "⏸"
            lines.append(
                f"{icon} #{row['id']} {ui.esc(str(row['title'])[:40])} — "
                f"{ui.esc(ui.fmt_dt(row['last_run_at']))}, "
                f"ошибок {row['error_count']}, найдено {row['total_found']}"
            )
    return "\n".join(lines)


async def show_status(ctx: BotContext, message: Message) -> None:
    stats = await ctx.worker.stats()
    await message.answer(_format_stats(stats), reply_markup=kb.status_menu())


# --------------------------------------------------------------------------- #
#                                 Router                                     #
# --------------------------------------------------------------------------- #


def build_router(ctx: BotContext) -> Router:
    router = Router(name="settings")

    @router.callback_query(F.data == "menu:settings")
    async def cb_settings(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await ui.answer_callback(callback)
        text, markup = await _render_settings(ctx, callback.from_user.id)
        await ui.safe_edit(callback, text, markup)  # type: ignore[arg-type]

    @router.callback_query(F.data == "set:interval_info")
    async def cb_interval_info(callback: CallbackQuery) -> None:
        await ui.answer_callback(
            callback, "Выбери интервал кнопками слева: 30с / 1м / 3м / 5м / 15м"
        )

    @router.callback_query(F.data.regexp(r"^set:interval:\d+$"))
    async def cb_interval(callback: CallbackQuery) -> None:
        value = int((callback.data or "").split(":")[2])
        if value not in ALLOWED_INTERVALS:
            await ui.answer_callback(callback, "Недопустимый интервал", alert=True)
            return
        user_id = callback.from_user.id
        settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
        settings.check_interval_sec = value
        await ctx.db.save_user_settings(settings)
        for search in await ctx.db.list_user_searches(user_id):
            if search.id is not None and search.is_active:
                await ctx.worker.force_reschedule(search.id, value)
        await ui.answer_callback(callback, f"Интервал: {ui.fmt_interval(value)}")
        text, markup = await _render_settings(ctx, user_id)
        await ui.safe_edit(callback, text, markup)  # type: ignore[arg-type]

    @router.callback_query(F.data.regexp(r"^set:rating:(any|40|45|48)$"))
    async def cb_rating(callback: CallbackQuery) -> None:
        code = (callback.data or "").split(":")[2]
        if code not in RATING_MAP:
            await ui.answer_callback(callback, "Недопустимый рейтинг", alert=True)
            return
        value = RATING_MAP[code]
        user_id = callback.from_user.id
        settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
        settings.min_rating = value
        await ctx.db.save_user_settings(settings)
        # Рейтинг из настроек — значение по умолчанию: применяем к поискам,
        # у которых собственный порог не задан. Дальше воркер использует
        # search.min_rating, поэтому изменение вступает в силу сразу.
        for search in await ctx.db.list_user_searches(user_id):
            if search.id is not None:
                await ctx.db.update_search(search.id, min_rating=value)
        await ui.answer_callback(
            callback, "Любой рейтинг" if value is None else f"Минимум {value:.1f}"
        )
        text, markup = await _render_settings(ctx, user_id)
        await ui.safe_edit(callback, text, markup)  # type: ignore[arg-type]

    @router.callback_query(F.data == "set:drop:toggle")
    async def cb_drop_toggle(callback: CallbackQuery) -> None:
        user_id = callback.from_user.id
        settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
        settings.notify_price_drop = not settings.notify_price_drop
        await ctx.db.save_user_settings(settings)
        await ui.answer_callback(
            callback, "Включено" if settings.notify_price_drop else "Выключено"
        )
        text, markup = await _render_settings(ctx, user_id)
        await ui.safe_edit(callback, text, markup)  # type: ignore[arg-type]

    # ------------------------------------------------------------------ #
    #                              Статус                                #
    # ------------------------------------------------------------------ #
    @router.callback_query(F.data == "menu:status")
    async def cb_status(callback: CallbackQuery) -> None:
        await ui.answer_callback(callback)
        stats = await ctx.worker.stats()
        await ui.safe_edit(callback, _format_stats(stats), kb.status_menu())

    # ------------------------------------------------------------------ #
    #                              Прокси                                #
    # ------------------------------------------------------------------ #
    async def _render_proxies(callback: CallbackQuery) -> None:
        user_id = callback.from_user.id
        settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
        pool = settings.proxy_pool or ctx.settings.proxy_list
        snapshot = ctx.avito.proxy_pool.snapshot()
        available = sum(1 for item in snapshot if item.get("available"))
        lines = ["🌐 <b>Прокси</b>", ""]
        if not pool:
            lines.append("<i>Пул пуст — запросы идут напрямую.</i>")
        else:
            for item in snapshot[:20]:
                status = "✅" if item["available"] else f"⏳ {item['cooldown_left']}с"
                lines.append(f"• <code>{ui.esc(str(item['proxy']))}</code> {status}")
        lines.extend(
            [
                "",
                "Формат: <code>http://user:pass@host:port</code> или "
                "<code>socks5://host:port</code>, по одному в строке.",
                "После 403/429 прокси уходит в cooldown автоматически.",
                f"Доступно сейчас: <b>{available}</b> из <b>{len(pool)}</b>",
            ]
        )
        await ui.safe_edit(callback, "\n".join(lines), kb.proxies_menu(len(pool), available))

    @router.callback_query(F.data == "proxy:menu")
    async def cb_proxy_menu(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await ui.answer_callback(callback)
        await _render_proxies(callback)

    @router.callback_query(F.data == "proxy:info")
    async def cb_proxy_info(callback: CallbackQuery) -> None:
        snapshot = ctx.avito.proxy_pool.snapshot()
        available = sum(1 for item in snapshot if item.get("available"))
        await ui.answer_callback(callback, f"Доступно {available} из {len(snapshot)}")

    @router.callback_query(F.data == "proxy:add")
    async def cb_proxy_add(callback: CallbackQuery, state: FSMContext) -> None:
        await ui.answer_callback(callback)
        await state.set_state(SettingsStates.waiting_proxies)
        await state.update_data({"return_to": "proxy:menu"})
        if isinstance(callback.message, Message):
            await ask_input(
                callback.message,
                state,
                "🌐 <b>Добавить прокси</b>\n\n"
                "Пришли список — по одному в строке или через запятую:\n"
                "<code>http://user:pass@1.2.3.4:8080</code>\n"
                "<code>socks5://5.6.7.8:1080</code>\n\n"
                "Поддерживаются схемы: " + ", ".join(sorted(SUPPORTED_PROXY_SCHEMES)),
                kb.cancel_only(),
                return_to="proxy:menu",
            )

    @router.callback_query(F.data == "proxy:clear")
    async def cb_proxy_clear(callback: CallbackQuery) -> None:
        user_id = callback.from_user.id
        settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
        settings.proxy_pool = []
        await ctx.db.save_user_settings(settings)
        ctx.avito.update_proxies([])
        await ui.answer_callback(callback, "Пул очищен")
        await _render_proxies(callback)

    @router.callback_query(F.data == "proxy:check")
    async def cb_proxy_check(callback: CallbackQuery) -> None:
        user_id = callback.from_user.id
        settings = await ctx.db.get_user_settings(user_id, ctx.settings.default_check_interval)
        pool = settings.proxy_pool or ctx.settings.proxy_list
        if not pool:
            await ui.answer_callback(callback, "Пул пуст", alert=True)
            return
        await ui.answer_callback(callback, "Проверяю…")
        results = await asyncio.gather(
            *(ctx.avito.check_proxy(proxy) for proxy in pool), return_exceptions=True
        )
        lines = ["🧪 <b>Проверка прокси</b>", ""]
        ok_count = 0
        for proxy, result in zip(pool, results, strict=True):
            masked = proxy.split("@")[-1]
            if isinstance(result, BaseException):
                lines.append(f"❌ <code>{ui.esc(masked)}</code> — {ui.esc(str(result)[:80])}")
                continue
            ok, latency, message = result
            if ok:
                ok_count += 1
                lines.append(f"✅ <code>{ui.esc(masked)}</code> — {latency} мс ({ui.esc(message)})")
            else:
                lines.append(f"❌ <code>{ui.esc(masked)}</code> — {ui.esc(message[:80])}")
        lines.extend(["", f"Рабочих: <b>{ok_count}</b> из <b>{len(pool)}</b>"])
        await ui.safe_edit(
            callback,
            "\n".join(lines),
            kb.proxies_menu(len(pool), ok_count),
        )

    # ------------------------------------------------------------------ #
    #                        FSM: ввод прокси                            #
    # ------------------------------------------------------------------ #
    @router.message(SettingsStates.waiting_proxies, F.text)
    async def fsm_proxies(message: Message, state: FSMContext) -> None:
        raw = (message.text or "").strip()
        if not raw or raw.startswith("/"):
            return
        user = message.from_user
        if user is None:
            await state.clear()
            return

        candidates = [
            chunk.strip()
            for chunk in raw.replace(",", "\n").replace(";", "\n").splitlines()
            if chunk.strip()
        ]
        valid: list[str] = []
        invalid: list[str] = []
        for candidate in candidates:
            try:
                valid.append(normalize_proxy(candidate))
            except ValueError:
                invalid.append(candidate)

        settings = await ctx.db.get_user_settings(user.id, ctx.settings.default_check_interval)
        merged: list[str] = list(settings.proxy_pool)
        for proxy in valid:
            if proxy not in merged:
                merged.append(proxy)
        settings.proxy_pool = merged
        await ctx.db.save_user_settings(settings)
        ctx.avito.update_proxies(merged)
        await consume_input(message, state)
        await state.clear()

        lines = [f"✅ Добавлено прокси: <b>{len(valid)}</b>"]
        if invalid:
            lines.append(f"⚠️ Пропущено (неверный формат): <b>{len(invalid)}</b>")
            for item in invalid[:5]:
                lines.append(f"• <code>{ui.esc(item[:60])}</code>")
        lines.append(f"Всего в пуле: <b>{len(merged)}</b>")
        await message.answer(
            "\n".join(lines),
            reply_markup=kb.proxies_menu(len(merged), len(merged)),
        )

    # ------------------------------------------------------------------ #
    #                            Команды                                 #
    # ------------------------------------------------------------------ #
    @router.message(Command("status"))
    async def cmd_status(message: Message) -> None:
        await show_status(ctx, message)

    @router.message(Command("settings"))
    async def cmd_settings(message: Message) -> None:
        await show_settings(ctx, message)

    return router
