"""Тесты моделей: нормализация ссылок, валидация, парсинг пользовательского ввода."""

from __future__ import annotations

import pytest
from app.models import (
    AvitoItem,
    ModelPriceRule,
    SearchTask,
    SellerType,
    UserSettings,
    format_price,
    format_storage,
    normalize_avito_url,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "https://m.avito.ru/moskva/telefony?cd=1&s=104&utm_source=tg",
            "https://www.avito.ru/moskva/telefony?s=104",
        ),
        (
            "avito.ru/rossiya/telefony?f=abc&s=105",
            "https://www.avito.ru/rossiya/telefony?f=abc&s=104",
        ),
        (
            "https://www.avito.ru/sankt-peterburg/telefony/",
            "https://www.avito.ru/sankt-peterburg/telefony?s=104",
        ),
    ],
)
def test_normalize_avito_url(raw: str, expected: str) -> None:
    assert normalize_avito_url(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "https://example.com/search",
        "https://www.avito.ru/",
        "https://www.avito.ru",
    ],
)
def test_normalize_avito_url_rejects(bad: str) -> None:
    with pytest.raises(ValueError):
        normalize_avito_url(bad)


def test_search_task_defaults() -> None:
    task = SearchTask(
        user_id=1,
        title="  Москва   iPhone  ",
        url="https://www.avito.ru/moskva/telefony",
    )
    assert task.title == "Москва iPhone"
    assert task.url.endswith("?s=104")
    assert task.is_active is True
    assert task.is_initialized is False
    assert task.notify_chat_id == 1


def test_search_task_chat_override() -> None:
    task = SearchTask(
        user_id=1,
        title="Тест",
        url="https://www.avito.ru/moskva/telefony",
        target_chat_id=-1001234567890,
    )
    assert task.notify_chat_id == -1001234567890


def test_model_price_rule_normalizes_key() -> None:
    # Память не входит в ключ: правило действует на все версии модели.
    rule = ModelPriceRule(user_id=1, model_key="13 128", max_price=38000)
    assert rule.model_key == "iphone 13"
    assert ModelPriceRule(user_id=1, model_key="15 pro max 256", max_price=90000).model_key == (
        "iphone 15 pro max"
    )


def test_user_settings_json_roundtrip() -> None:
    settings = UserSettings(
        user_id=7, stop_words=["битый", "копия"], proxy_pool=["http://1.2.3.4:80"]
    )
    assert '"битый"' in settings.stop_words_json()
    restored = UserSettings.model_validate(
        {
            "user_id": 7,
            "stop_words": settings.stop_words_json(),
            "proxy_pool": settings.proxy_pool_json(),
        }
    )
    assert restored.stop_words == ["битый", "копия"]
    assert restored.proxy_pool == ["http://1.2.3.4:80"]


def test_avito_item_helpers() -> None:
    item = AvitoItem(item_id="999", title="iPhone 13", price=30000, seller_type=SellerType.PRIVATE)
    assert item.has_price
    assert item.canonical_url() == "https://www.avito.ru/999"
    assert "iphone 13" in item.searchable_text


def test_formatters() -> None:
    assert format_price(38000) == "38 000 ₽"
    assert format_price(None) == "—"
    assert format_storage(128) == "128 ГБ"
    assert format_storage(1024) == "1 ТБ"
