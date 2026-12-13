"""FSM-состояния мастера добавления поиска и настроек."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class AddSearchStates(StatesGroup):
    """Мастер «➕ Добавить поиск»."""

    waiting_url = State()
    waiting_title = State()
    waiting_max_price = State()
    waiting_chat_id = State()


class SearchEditStates(StatesGroup):
    """Редактирование найденного поиска из карточки."""

    waiting_max_price = State()
    waiting_discount = State()
    waiting_chat_id = State()


class PriceRuleStates(StatesGroup):
    """Таблица «Цены по моделям»."""

    waiting_rule = State()


class StopWordsStates(StatesGroup):
    """Управление стоп-словами."""

    waiting_add = State()
    waiting_remove = State()


class SettingsStates(StatesGroup):
    """Настройки парсера."""

    waiting_proxies = State()


class BlacklistStates(StatesGroup):
    """Ручное добавление записи в ЧС (необязательный сценарий)."""

    waiting_entry = State()
