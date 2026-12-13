"""Интеграционные тесты хендлеров через ``Dispatcher.feed_update`` (без сети).

Подменяем транспорт aiogram на фейковую сессию, которая записывает вызовы
Bot API и возвращает корректные объекты (Message). Avito тоже подменён.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest
import pytest_asyncio
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import TelegramMethod
from aiogram.methods.base import TelegramType
from aiogram.types import (
    CallbackQuery,
    Chat,
    Message,
    Update,
    User,
)
from app.bot.context import BotContext
from app.bot.filters import AccessFilter
from app.bot.handlers import build_root_router
from app.bot.middlewares import AccessMiddleware, ErrorMiddleware
from app.config import Settings
from app.models import ParsedPage
from app.services.notifier import TelegramNotifier
from app.services.worker import Worker
from app.storage.db import Database
from tests.test_worker import FakeAvito, _item

_SUPPORTED_METHODS = frozenset(
    {
        "SendMessage",
        "EditMessageText",
        "EditMessageCaption",
        "EditMessageReplyMarkup",
        "DeleteMessage",
        "GetChat",
    }
)


class MockedSession(BaseSession):
    """Сессия, которая не ходит в сеть, а записывает вызовы методов."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[TelegramMethod[Any]] = []
        self._message_id = 100

    async def close(self) -> None:  # noqa: D401 - требование интерфейса
        return None

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[TelegramType],
        timeout: int | None = None,
    ) -> TelegramType:
        self.requests.append(method)
        self._message_id += 1
        if type(method).__name__ not in _SUPPORTED_METHODS:
            raise TelegramAPIError(
                method=method,
                message=f"Bad Request: method {type(method).__name__} is not supported",
            )
        chat_id = _chat_id_of(method)
        return Message(
            message_id=self._message_id,
            date=datetime.now(tz=UTC),
            chat=Chat(id=chat_id, type=ChatType.PRIVATE),
            text="ok",
        )  # type: ignore[return-value]

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncIterator[bytes]:
        if False:  # pragma: no cover - генератор должен быть пустым
            yield b""
        return

    # --- удобные хелперы для тестов ------------------------------------
    def texts(self) -> list[str]:
        result: list[str] = []
        for method in self.requests:
            text = getattr(method, "text", None) or getattr(method, "caption", None)
            if isinstance(text, str):
                result.append(text)
        return result

    def method_names(self) -> list[str]:
        return [type(method).__name__ for method in self.requests]

    def last(self, name: str) -> TelegramMethod[Any] | None:
        for method in reversed(self.requests):
            if type(method).__name__ == name:
                return method
        return None


async def _fake_get_chat(self: Bot, chat_id: int | str, *args: Any, **kwargs: Any) -> Chat:
    return Chat(id=int(chat_id), type=ChatType.CHANNEL, title=f"chat-{chat_id}")


def _chat_id_of(method: TelegramMethod[Any]) -> int:
    chat_id = getattr(method, "chat_id", None)
    if isinstance(chat_id, int):
        return chat_id
    return 1001


USER = User(id=1001, is_bot=False, first_name="Тест", username="tester")
CHAT = Chat(id=1001, type=ChatType.PRIVATE)


def _message_update(text: str, message_id: int = 1) -> Update:
    return Update(
        update_id=message_id,
        message=Message(
            message_id=message_id,
            date=datetime.now(tz=UTC),
            chat=CHAT,
            from_user=USER,
            text=text,
        ),
    )


def _callback_update(data: str, message_id: int = 50) -> Update:
    message = Message(
        message_id=message_id,
        date=datetime.now(tz=UTC),
        chat=CHAT,
        from_user=USER,
        text="menu",
    )
    return Update(
        update_id=1000 + message_id,
        callback_query=CallbackQuery(
            id=f"cb-{message_id}",
            from_user=USER,
            chat_instance="ci",
            data=data,
            message=message,
        ),
    )


@dataclass
class Harness:
    bot: Bot
    dispatcher: Dispatcher
    session: MockedSession
    db: Database
    worker: Worker
    avito: FakeAvito
    settings: Settings
    update_id: int = field(default=0)

    async def feed(self, update: Update) -> None:
        # Update — frozen-модель: собираем копию с уникальным update_id.
        self.update_id += 1
        payload = update.model_copy(update={"update_id": self.update_id})
        await self.dispatcher.feed_update(self.bot, payload)


@pytest_asyncio.fixture()
async def harness(db: Database, settings: Settings) -> AsyncIterator[Harness]:
    session = MockedSession()
    bot = Bot(
        token=settings.token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    bot.get_chat = _fake_get_chat.__get__(bot, Bot)  # type: ignore[method-assign]
    avito = FakeAvito()
    notifier = TelegramNotifier(bot, concurrency=1)
    worker = Worker(db, avito, notifier, settings)  # type: ignore[arg-type]
    dispatcher = Dispatcher(storage=MemoryStorage())
    ctx = BotContext(
        settings=settings,
        db=db,
        worker=worker,
        avito=avito,  # type: ignore[arg-type]
        notifier=notifier,
        bot=bot,
    )
    access_filter = AccessFilter(settings)
    for observer in (dispatcher.message, dispatcher.callback_query):
        observer.filter(access_filter)
        observer.outer_middleware(ErrorMiddleware())
    dispatcher.message.outer_middleware(AccessMiddleware(settings))
    dispatcher.callback_query.outer_middleware(AccessMiddleware(settings))
    dispatcher.include_router(build_root_router(ctx))
    try:
        yield Harness(
            bot=bot,
            dispatcher=dispatcher,
            session=session,
            db=db,
            worker=worker,
            avito=avito,
            settings=settings,
        )
    finally:
        await bot.session.close()


@pytest.mark.asyncio()
async def test_start_shows_menu(harness: Harness) -> None:
    await harness.feed(_message_update("/start"))
    texts = harness.session.texts()
    assert any("Привет" in text for text in texts)
    markup = harness.session.last("SendMessage")
    reply_markup = getattr(markup, "reply_markup", None)
    assert reply_markup is not None
    buttons = [button.text for row in reply_markup.inline_keyboard for button in row]
    assert any("Мои поиски" in button for button in buttons)


@pytest.mark.asyncio()
async def test_searches_empty_state(harness: Harness) -> None:
    await harness.feed(_callback_update("menu:searches"))
    edited = harness.session.last("EditMessageText")
    assert edited is not None
    text = getattr(edited, "text", "")
    assert "Пока пусто" in text


@pytest.mark.asyncio()
async def test_add_wizard_full_flow(harness: Harness) -> None:
    await harness.feed(_callback_update("menu:add"))
    wizard_prompt = harness.session.texts()[-1]
    assert "шаг 1 из 3" in wizard_prompt

    await harness.feed(_message_update("https://example.com/not-avito", 2))
    assert "avito.ru" in harness.session.texts()[-1]

    await harness.feed(_message_update("https://m.avito.ru/moskva/telefony?cd=1&s=104", 3))
    assert "Шаг 2 из 3" in harness.session.texts()[-1]

    await harness.feed(_message_update("Москва iPhone 13", 4))
    assert "Шаг 3 из 3" in harness.session.texts()[-1]

    harness.avito.pages["https://www.avito.ru/moskva/telefony?s=104"] = ParsedPage(
        url="https://www.avito.ru/moskva/telefony?s=104",
        items=[_item("1", 39000), _item("2", 25000)],
        source="html",
    )

    await harness.feed(_message_update("38000", 5))
    searches = await harness.db.list_user_searches(1001)
    assert len(searches) == 1
    assert searches[0].title == "Москва iPhone 13"
    assert searches[0].max_price == 38000
    assert searches[0].url.endswith("s=104")
    assert searches[0].is_initialized is True


@pytest.mark.asyncio()
async def test_search_card_and_toggle(harness: Harness) -> None:
    await harness.feed(_message_update("https://www.avito.ru/moskva/telefony", 1))
    # Нет активного FSM — сообщение должно уйти в fallback (или быть проигнорировано).
    from app.models import SearchTask

    search_id = await harness.db.add_search(
        SearchTask(
            user_id=1001,
            title="Тест",
            url="https://www.avito.ru/moskva/telefony",
            max_price=40000,
        )
    )
    await harness.feed(_callback_update(f"search:{search_id}", 2))
    edited = harness.session.last("EditMessageText")
    assert edited is not None and "Макс. цена" in getattr(edited, "text", "")

    await harness.feed(_callback_update(f"search:{search_id}:toggle", 3))
    refreshed = await harness.db.get_search(search_id)
    assert refreshed is not None and refreshed.is_active is False


@pytest.mark.asyncio()
async def test_stop_words_flow(harness: Harness) -> None:
    await harness.feed(_callback_update("menu:words", 1))
    await harness.feed(_callback_update("words:add", 2))
    await harness.feed(_message_update("витрина, тестовый скрап", 3))
    settings = await harness.db.get_user_settings(1001)
    assert "витрина" in settings.stop_words
    assert "тестовый скрап" in settings.stop_words

    await harness.feed(_callback_update("menu:words", 4))
    index = settings.stop_words.index("витрина")
    await harness.feed(_callback_update(f"words:del:{index}", 5))
    settings = await harness.db.get_user_settings(1001)
    assert "витрина" not in settings.stop_words


@pytest.mark.asyncio()
async def test_price_rule_flow(harness: Harness) -> None:
    await harness.feed(_callback_update("menu:prices", 1))
    await harness.feed(_callback_update("rules:add", 2))
    await harness.feed(_message_update("13 128 38000", 3))
    rules = await harness.db.list_model_rules(1001)
    assert len(rules) == 1
    assert rules[0].model_key == "iphone 13"
    assert rules[0].max_price == 38000

    await harness.feed(_callback_update(f"rules:del:{rules[0].id}", 4))
    assert await harness.db.list_model_rules(1001) == []


@pytest.mark.asyncio()
async def test_settings_interval_update(harness: Harness) -> None:
    await harness.feed(_callback_update("menu:settings", 1))
    await harness.feed(_callback_update("set:interval:60", 2))
    settings = await harness.db.get_user_settings(1001)
    assert settings.check_interval_sec == 60

    await harness.feed(_callback_update("set:drop:toggle", 3))
    settings = await harness.db.get_user_settings(1001)
    assert settings.notify_price_drop is False


@pytest.mark.asyncio()
async def test_access_denied_for_foreign_user(db: Database, settings: Settings) -> None:
    settings.admin_ids = [999]
    session = MockedSession()
    bot = Bot(
        token=settings.token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    bot.get_chat = _fake_get_chat.__get__(bot, Bot)  # type: ignore[method-assign]
    avito = FakeAvito()
    notifier = TelegramNotifier(bot, concurrency=1)
    worker = Worker(db, avito, notifier, settings)  # type: ignore[arg-type]
    dispatcher = Dispatcher(storage=MemoryStorage())
    ctx = BotContext(
        settings=settings,
        db=db,
        worker=worker,
        avito=avito,  # type: ignore[arg-type]
        notifier=notifier,
        bot=bot,
    )
    dispatcher.message.filter(AccessFilter(settings))
    dispatcher.message.outer_middleware(AccessMiddleware(settings))
    dispatcher.include_router(build_root_router(ctx))

    await dispatcher.feed_update(bot, _message_update("/start"))
    texts = session.texts()
    assert any("Доступ закрыт" in text for text in texts)
    assert not any("Привет" in text for text in texts)
    await bot.session.close()


@pytest.mark.asyncio()
async def test_bind_group_by_forwarded_message(harness: Harness) -> None:
    from datetime import datetime

    from aiogram.types import Chat as TgChat
    from aiogram.types import MessageOriginChannel
    from app.models import SearchTask

    search_id = await harness.db.add_search(
        SearchTask(user_id=1001, title="Тест", url="https://www.avito.ru/moskva/telefony")
    )
    await harness.feed(_callback_update(f"search:{search_id}:chat_manual", 1))
    await harness.feed(_callback_update(f"search:{search_id}:chat", 2))

    forwarded = Message(
        message_id=3,
        date=datetime.now(tz=UTC),
        chat=CHAT,
        from_user=USER,
        forward_origin=MessageOriginChannel(
            date=datetime.now(tz=UTC),
            chat=TgChat(id=-1001234567890, type=ChatType.CHANNEL, title="Deals"),
            message_id=42,
        ),
    )
    await harness.feed(Update(update_id=3, message=forwarded))

    refreshed = await harness.db.get_search(search_id)
    assert refreshed is not None
    assert refreshed.target_chat_id == -1001234567890
    # чат запомнили для диагностики
    chats = await harness.db.list_known_chats()
    assert chats and chats[0]["chat_id"] == -1001234567890


@pytest.mark.asyncio()
async def test_manual_chat_id_input(harness: Harness) -> None:
    from app.models import SearchTask

    search_id = await harness.db.add_search(
        SearchTask(user_id=1001, title="Тест", url="https://www.avito.ru/moskva/telefony")
    )
    await harness.feed(_callback_update(f"search:{search_id}:chat_manual", 1))
    await harness.feed(_message_update("-1009876543210", 2))
    refreshed = await harness.db.get_search(search_id)
    assert refreshed is not None and refreshed.target_chat_id == -1009876543210

    # некорректный ввод не должен ломать состояние
    await harness.feed(_callback_update(f"search:{search_id}:chat_manual", 3))
    await harness.feed(_message_update("не число", 4))
    refreshed = await harness.db.get_search(search_id)
    assert refreshed is not None and refreshed.target_chat_id == -1009876543210


@pytest.mark.asyncio()
async def test_blacklist_from_item_card(harness: Harness) -> None:
    # Ограничение Telegram: в callback_data нет пробелов, поэтому модель
    # кодируется через подчёркивания ("iphone_13_128").
    await harness.feed(_callback_update("bl:m:1:iphone_13_128", 1))
    entries = await harness.db.list_blacklist(1001)
    assert entries and entries[0].model_key == "iphone_13_128"
    entry_id = entries[0].id
    await harness.feed(_callback_update("menu:blacklist", 2))
    await harness.feed(_callback_update(f"bl:del:{entry_id}", 3))
    assert await harness.db.list_blacklist(1001) == []


@pytest.mark.asyncio()
async def test_delete_search_flow(harness: Harness) -> None:
    from app.models import SearchTask

    search_id = await harness.db.add_search(
        SearchTask(user_id=1001, title="Удалить меня", url="https://www.avito.ru/moskva/telefony")
    )
    await harness.feed(_callback_update(f"search:{search_id}:del", 1))
    await harness.feed(_callback_update(f"search:{search_id}:del_yes", 2))
    assert await harness.db.get_search(search_id) is None


@pytest.mark.asyncio()
async def test_proxy_add_and_clear(harness: Harness) -> None:
    await harness.feed(_callback_update("proxy:add", 1))
    await harness.feed(
        _message_update("http://user:pass@1.2.3.4:8080\nsocks5://5.6.7.8:1080\nмусор", 2)
    )
    settings = await harness.db.get_user_settings(1001)
    assert "http://user:pass@1.2.3.4:8080" in settings.proxy_pool
    assert "socks5://5.6.7.8:1080" in settings.proxy_pool
    assert all("мусор" not in proxy for proxy in settings.proxy_pool)

    await harness.feed(_callback_update("proxy:clear", 3))
    settings = await harness.db.get_user_settings(1001)
    assert settings.proxy_pool == []


@pytest.mark.asyncio()
async def test_price_edit_flow(harness: Harness) -> None:
    from app.models import SearchTask

    search_id = await harness.db.add_search(
        SearchTask(user_id=1001, title="Тест", url="https://www.avito.ru/moskva/telefony")
    )
    await harness.feed(_callback_update(f"search:{search_id}:price_manual", 1))
    await harness.feed(_message_update("42 500", 2))
    refreshed = await harness.db.get_search(search_id)
    assert refreshed is not None and refreshed.max_price == 42500

    await harness.feed(_callback_update(f"search:{search_id}:discount_manual", 3))
    await harness.feed(_message_update("abc", 4))
    refreshed = await harness.db.get_search(search_id)
    assert refreshed is not None and refreshed.discount_pct == 10.0
    await harness.feed(_message_update("15", 5))
    refreshed = await harness.db.get_search(search_id)
    assert refreshed is not None and refreshed.discount_pct == 15.0


@pytest.mark.asyncio()
async def test_run_now_shows_summary(harness: Harness) -> None:
    from app.models import ParsedPage, SearchTask

    search_id = await harness.db.add_search(
        SearchTask(user_id=1001, title="Тест", url="https://www.avito.ru/moskva/telefony")
    )
    harness.avito.pages["https://www.avito.ru/moskva/telefony?s=104"] = ParsedPage(
        url="https://www.avito.ru/moskva/telefony?s=104",
        items=[_item("1", 39000)],
        source="html",
    )
    await harness.feed(_callback_update(f"search:{search_id}:run", 1))
    texts = harness.session.texts()
    assert any("Прогон завершён" in text for text in texts)


@pytest.mark.asyncio()
async def test_preview_button(harness: Harness) -> None:
    from app.models import ParsedPage, SearchTask

    search_id = await harness.db.add_search(
        SearchTask(user_id=1001, title="Тест", url="https://www.avito.ru/moskva/telefony")
    )
    harness.avito.pages["https://www.avito.ru/moskva/telefony?s=104"] = ParsedPage(
        url="https://www.avito.ru/moskva/telefony?s=104",
        items=[_item("1", 30000)],
        source="html",
    )
    await harness.feed(_callback_update(f"search:{search_id}:preview", 1))
    texts = harness.session.texts()
    assert any("Отправил лучших предложений" in text for text in texts)
