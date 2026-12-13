"""Тесты движка оценки: модели, стоп-слова, медиана, вердикты."""

from __future__ import annotations

import pytest
from app.models import DealStatus, SearchTask, SellerType
from app.services.deal_analyzer import (
    AnalyzerContext,
    DealAnalyzer,
    StopWordMatcher,
    compute_median,
    format_model_key,
    lookup_rule_price,
    model_without_storage,
    parse_model,
    parse_price_rule_input,
    rank_deals,
)


@pytest.mark.parametrize(
    ("text", "key", "storage"),
    [
        ("iPhone 13 128GB идеал", "iphone 13 128", 128),
        ("айфон 13 про макс 256", "iphone 13 pro max 256", 256),
        ("iPhone XR 64", "iphone xr 64", 64),
        ("iPhone 15 Pro Max 1TB", "iphone 15 pro max 1024", 1024),
        ("iPhone SE 2020 64gb", "iphone se 2020 64", 64),
        ("iPhone 16e 128", "iphone 16e 128", 128),
        ("13 128", "iphone 13 128", 128),
        ("15 pro 256", "iphone 15 pro 256", 256),
    ],
)
def test_parse_model(text: str, key: str, storage: int) -> None:
    info = parse_model(text)
    assert info is not None
    assert info.key == key
    assert info.storage_gb == storage


@pytest.mark.parametrize(
    "text",
    ["чехол силиконовый", "коробка пустая", "Samsung Galaxy S23", "Xiomi 13 128", ""],
)
def test_parse_model_returns_none(text: str) -> None:
    assert parse_model(text) is None or text == ""
    if text:
        info = parse_model(text)
        assert info is None


def test_parse_model_rejects_impossible_storage() -> None:
    info = parse_model("iPhone 5 256GB")
    assert info is not None and info.storage_gb is None


@pytest.mark.parametrize(
    ("raw", "expected_key", "expected_price"),
    [
        ("13 128 38000", "iphone 13 128", 38000),
        ("iPhone 13 Pro Max 256 — 65 000", "iphone 13 pro max 256", 65000),
        ("15 95000", "iphone 15", 95000),
        ("13 128 38к", "iphone 13 128", 38000),
        ("se 2020 64 12000", "iphone se 2020 64", 12000),
        ("iphone 13 128 = 37 000", "iphone 13 128", 37000),
    ],
)
def test_parse_price_rule_input(raw: str, expected_key: str, expected_price: int) -> None:
    key, price = parse_price_rule_input(raw)
    assert key == expected_key
    assert price == expected_price


@pytest.mark.parametrize("raw", ["", "13 128", "просто текст", "цена 40000"])
def test_parse_price_rule_input_errors(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_price_rule_input(raw)


def test_stop_words_scope_and_negation(make_item: object) -> None:
    matcher = StopWordMatcher(["не работает", "чехол", "ремонт", "коробка от"])
    item = make_item(item_id="1", description="в идеале, без ремонта, чехол в подарок")  # type: ignore[operator]
    assert matcher.find(item) is None

    broken = make_item(item_id="2", description="не работает face id")  # type: ignore[operator]
    hit = matcher.find(broken)
    assert hit is not None and hit.word == "не работает"

    accessory = make_item(item_id="3", title="Чехол для iPhone 13")  # type: ignore[operator]
    hit = matcher.find(accessory)
    assert hit is not None and hit.scope == "title"


def test_median_and_rules() -> None:
    assert compute_median([1, 2]) is None
    assert compute_median([100, 200, 30000]) == 200
    assert lookup_rule_price({"iphone 13": 40000}, "iphone 13 128") == 40000
    assert (
        lookup_rule_price({"iphone 13 64": 30000, "iphone 13 256": 50000}, "iphone 13 128") == 30000
    )
    assert model_without_storage("iphone 13 128") == "iphone 13"
    assert format_model_key("iphone 13 pro max 256") == "iPhone 13 Pro Max 256 ГБ"


def _analyzer(
    stop_words: tuple[str, ...] = (), rules: dict[str, int] | None = None
) -> DealAnalyzer:
    return DealAnalyzer(AnalyzerContext(stop_words=stop_words, rules=rules or {}))


def test_initial_run_marks_deals(search_task: SearchTask, make_item: object) -> None:
    analyzer = _analyzer()
    item = make_item(price=39000)  # type: ignore[operator]
    evaluation = analyzer.evaluate(item, search_task, market_median=45000, initial_run=True)
    assert evaluation.is_deal
    assert evaluation.status is DealStatus.NOT_INITIALIZED
    assert "ниже лимита" in evaluation.reason


def test_price_too_high(search_task: SearchTask, make_item: object) -> None:
    analyzer = _analyzer()
    item = make_item(price=60000)  # type: ignore[operator]
    evaluation = analyzer.evaluate(item, search_task, market_median=65000, initial_run=False)
    assert not evaluation.is_deal
    assert evaluation.status is DealStatus.PRICE_TOO_HIGH


def test_stop_word_blocks_deal(search_task: SearchTask, make_item: object) -> None:
    analyzer = _analyzer(stop_words=("ремонт",))
    item = make_item(price=10000, description="требуется ремонт")  # type: ignore[operator]
    evaluation = analyzer.evaluate(item, search_task, initial_run=False)
    assert not evaluation.is_deal
    assert evaluation.status is DealStatus.STOP_WORD


def test_only_private_filter(search_task: SearchTask, make_item: object) -> None:
    search_task.only_private = True
    analyzer = _analyzer()
    item = make_item(price=10000, seller_type=SellerType.COMPANY)  # type: ignore[operator]
    evaluation = analyzer.evaluate(item, search_task, initial_run=False)
    assert not evaluation.is_deal
    assert evaluation.status is DealStatus.SELLER_TYPE


def test_price_drop_logic(search_task: SearchTask, make_item: object) -> None:
    analyzer = _analyzer()
    item = make_item(price=39000)  # type: ignore[operator]
    unchanged = analyzer.evaluate(item, search_task, previous_price=40000, initial_run=False)
    assert not unchanged.is_deal
    assert unchanged.status is DealStatus.PRICE_DROP_TOO_SMALL

    dropped = make_item(price=36000)  # type: ignore[operator]
    good = analyzer.evaluate(dropped, search_task, previous_price=40000, initial_run=False)
    assert good.is_deal
    assert good.status is DealStatus.DEAL
    assert "упала" in good.reason


def test_model_rule_drives_deal(search_task: SearchTask, make_item: object) -> None:
    search_task.max_price = 20000
    analyzer = _analyzer(rules={"iphone 13 128": 45000})
    item = make_item(price=44000)  # type: ignore[operator]
    evaluation = analyzer.evaluate(item, search_task, initial_run=False)
    assert evaluation.is_deal
    assert evaluation.matched_rule_price == 45000


def test_rank_deals_sorted_by_discount(search_task: SearchTask, make_item: object) -> None:
    analyzer = _analyzer()
    items = [
        make_item(item_id="a", price=39000),  # type: ignore[operator]
        make_item(item_id="b", price=30000),  # type: ignore[operator]
        make_item(item_id="c", price=35000),  # type: ignore[operator]
    ]
    evaluations = analyzer.evaluate_many(items, search_task, {}, initial_run=True)
    ranked = rank_deals(evaluations)
    assert [evaluation.item.item_id for evaluation in ranked][0] == "b"


def test_missing_price(search_task: SearchTask, make_item: object) -> None:
    analyzer = _analyzer()
    item = make_item(price=None)  # type: ignore[operator]
    evaluation = analyzer.evaluate(item, search_task)
    assert evaluation.status is DealStatus.NO_PRICE
