"""Роутеры бота, собранные в один корневой роутер."""

from __future__ import annotations

from aiogram import Router

from app.bot.context import BotContext
from app.bot.handlers import common, prices, searches, settings, stopwords
from app.utils.logging import get_logger

log = get_logger(__name__)


def build_root_router(ctx: BotContext) -> Router:
    """Собирает все фича-роутеры. Порядок важен: конкретные FSM-хендлеры раньше общих."""

    root = Router(name="root")
    root.include_router(searches.build_router(ctx))
    root.include_router(prices.build_router(ctx))
    root.include_router(stopwords.build_router(ctx))
    root.include_router(settings.build_router(ctx))
    root.include_router(common.build_router(ctx))
    log.debug("router.built routers=%s", len(root.sub_routers))
    return root


__all__ = ["build_root_router"]
