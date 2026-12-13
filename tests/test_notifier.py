"""Тесты HTML-экранирования и сборки карточки объявления."""

from __future__ import annotations

import pytest
from app.models import DealEvaluation, DealStatus, SearchTask, SellerType
from app.services.notifier import (
    build_initial_summary,
    build_item_keyboard,
    build_item_message,
    esc,
    sanitize_text,
    truncate,
)


def _evaluation(make_item: object, search_task: SearchTask) -> DealEvaluation:
    item = make_item(  # type: ignore[operator]
        title="iPhone 13 <b>128</b> & идеал",
        description="Отличное <script>alert(1)</script> состояние & без ремонта",
        price=38000,
        seller_type=SellerType.PRIVATE,
    )
    return DealEvaluation(
        item=item,
        status=DealStatus.DEAL,
        is_deal=True,
        reason="ниже лимита <b>40 000 ₽</b> на 2 000 ₽",
        model_key="iphone 13 128",
    )


def test_esc_and_truncate() -> None:
    assert esc("<script>") == "&lt;script&gt;"
    assert esc(None) == ""
    assert truncate("a" * 300, 10).endswith("…")
    assert sanitize_text("<b>привет</b>") == "привет"


def test_message_is_fully_escaped(make_item: object, search_task: SearchTask) -> None:
    text = build_item_message(_evaluation(make_item, search_task), search_task)
    assert "<script>" not in text
    assert "</script>" not in text
    assert "alert(1)" in text  # содержимое сохранено, теги вырезаны
    assert "&amp;" in text
    assert "<blockquote>" in text
    assert "38 000 ₽" in text
    assert "частное лицо" in text
    assert "https://www.avito.ru/123456789" in text


def test_keyboard_has_url_and_blacklist(make_item: object, search_task: SearchTask) -> None:
    search_task.id = 7
    markup = build_item_keyboard(_evaluation(make_item, search_task), search_task)
    buttons = [button for row in markup.inline_keyboard for button in row]
    assert buttons[0].url == "https://www.avito.ru/123456789"
    callbacks = [button.callback_data for button in buttons if button.callback_data]
    assert any(data.startswith("bl:m:7:") for data in callbacks)
    assert all(len(data.encode()) <= 64 for data in callbacks)


def test_initial_summary(search_task: SearchTask, make_item: object) -> None:
    evaluation = _evaluation(make_item, search_task)
    summary = build_initial_summary(search_task, [evaluation], 42)
    assert "42" in summary
    assert "Поиск запущен" in summary


def test_photo_fallback_text(make_item: object, search_task: SearchTask) -> None:
    from app.services.notifier import TelegramNotifier

    evaluation = _evaluation(make_item, search_task)
    plain = TelegramNotifier._plain_text(evaluation, search_task)
    assert plain.count("<b>") == 0
    assert "38 000 ₽" in plain


def test_notifier_requires_coroutine_factory() -> None:
    from app.services.notifier import TelegramNotifier

    notifier = TelegramNotifier(None)  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        # Не-корутинная фабрика должна падать, а не «тихо» возвращать None.
        import asyncio

        asyncio.run(notifier._call(lambda: 42, "test"))  # type: ignore[arg-type,return-value]
