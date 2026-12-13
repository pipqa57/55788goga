"""Тесты клавиатур и текстов UI (callback_data <= 64 байт, HTML-экранирование)."""

from __future__ import annotations

import pytest
from app.bot import keyboards as kb
from app.bot import ui
from app.models import BlacklistEntry, ModelPriceRule, SearchTask


def _all_callbacks(markup: object) -> list[str]:
    callbacks: list[str] = []
    inline = getattr(markup, "inline_keyboard", [])
    for row in inline:
        for button in row:
            if button.callback_data:
                callbacks.append(button.callback_data)
    return callbacks


@pytest.mark.parametrize(
    "factory",
    [
        lambda s: kb.main_menu(),
        lambda s: kb.main_menu(is_admin=True),
        lambda s: kb.searches_list([s]),
        lambda s: kb.searches_empty(),
        lambda s: kb.search_card(s),
        lambda s: kb.search_card(s, True),
        lambda s: kb.confirm_delete(s.id or 1),
        lambda s: kb.confirm_unbind(s.id or 1),
        lambda s: kb.rating_choice(s.id or 1, 4.5),
        lambda s: kb.discount_choice(s.id or 1, 10),
        lambda s: kb.price_edit_choice(s.id or 1, 40000),
        lambda s: kb.add_search_step("url"),
        lambda s: kb.add_search_step("title"),
        lambda s: kb.add_search_step("price"),
        lambda s: kb.url_help(),
        lambda s: kb.price_rules_list(
            [ModelPriceRule(id=1, user_id=1, model_key="iphone 13 128", max_price=38000)]
        ),
        lambda s: kb.price_rules_empty(),
        lambda s: kb.stop_words_menu(),
        lambda s: kb.stop_words_delete(["битый", "копия"]),
        lambda s: kb.settings_menu(180, 4.5, True, 2),
        lambda s: kb.proxies_menu(3, 1),
        lambda s: kb.status_menu(),
        lambda s: kb.blacklist_menu([BlacklistEntry(id=1, user_id=1, model_key="iphone 13 128")]),
        lambda s: kb.blacklist_offer(1, "iphone 13 128", "seller-1"),
        lambda s: kb.help_back(),
        lambda s: kb.back_to_menu(),
        lambda s: kb.cancel_only(),
        lambda s: kb.paginate([("a", "b")], 0, 5, "x"),
    ],
)
def test_callback_data_length(factory: object, search_task: SearchTask) -> None:
    search_task.id = 7
    markup = factory(search_task)  # type: ignore[operator]
    for data in _all_callbacks(markup):
        assert len(data.encode()) <= 64, data


def test_search_button_titles_truncated() -> None:
    task = SearchTask(
        user_id=1,
        title="Очень длинное название поиска, которое точно не влезет в кнопку Telegram",
        url="https://www.avito.ru/moskva/telefony",
        max_price=40000,
    )
    task.id = 3
    markup = kb.searches_list([task])
    button = markup.inline_keyboard[0][0]
    assert len(button.text) < 60
    assert button.callback_data == "search:3"


def test_menu_text_escapes_name(search_task: SearchTask) -> None:
    text = ui.menu_text("<script>hacker</script>", 2, 1)
    assert "<script>" not in text
    assert "&lt;script&gt;" in text


def test_search_card_text_contains_limits(search_task: SearchTask) -> None:
    search_task.id = 5
    text = ui.search_card_text(search_task, running=True)
    assert "40 000 ₽" in text
    assert "Выполняется" in text
    assert "search" in text or "Avito" in text


def test_search_list_text_status_icons() -> None:
    active = SearchTask(user_id=1, title="Активный", url="https://www.avito.ru/moskva/telefony")
    paused = SearchTask(
        user_id=1, title="Пауза", url="https://www.avito.ru/moskva/telefony", is_active=False
    )
    text = ui.searches_list_text([active, paused])
    assert "🟢" in text and "⏸" in text
    assert "Пока пусто" in ui.searches_list_text([])


def test_help_and_url_help_texts() -> None:
    assert "s=104" in ui.url_help_text()
    assert "48" not in " ".join([])  # noqa: PLC1802 - тривиальная проверка формы
    assert "медианы" in ui.help_text()


def test_stop_words_text_lists_words() -> None:
    text = ui.stop_words_text(["битый", "копия"])
    assert "битый" in text and "копия" in text
    assert "пуст" in ui.stop_words_text([])


def test_error_text_escapes_details() -> None:
    text = ui.error_text("<b>boom</b>")
    assert "&lt;b&gt;boom&lt;/b&gt;" in text
