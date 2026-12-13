"""Тесты парсера Avito на сохранённых фрагментах разметки."""

from __future__ import annotations

import json
import urllib.parse

import pytest
from app.models import SellerType
from app.services.avito_client import (
    ProxyPool,
    build_headers,
    build_item_url,
    detect_captcha,
    detect_seller_type,
    extract_badges,
    extract_item_id,
    items_from_json_documents,
    parse_html_items,
    parse_initial_data,
    parse_price,
    parse_rating,
    parse_reviews,
    parse_search_page,
    sort_by_date,
)

HTML_CARD = """
<div data-marker="item" data-item-id="111222333">
  <a data-marker="item-title" itemprop="url" href="/moskva/telefony/iphone_12_64_111222333">
    <h3 itemprop="name">iPhone 12 64GB</h3>
  </a>
  <meta itemprop="price" content="32000">
  <img src="//img.avito.st/a.jpg">
  <div class="seller-info">Частное лицо · 4,8 · 45 отзывов</div>
  <div class="badge">Авито Доставка</div>
  <div class="item-date">сегодня</div>
</div>
"""


def test_parse_html_items() -> None:
    items = parse_html_items(f"<html>{HTML_CARD}</html>")
    assert len(items) == 1
    item = items[0]
    assert item.item_id == "111222333"
    assert item.title == "iPhone 12 64GB"
    assert item.price == 32000
    assert item.image_url == "https://img.avito.st/a.jpg"
    assert item.seller_rating == 4.8
    assert item.reviews_count == 45
    assert item.seller_type is SellerType.PRIVATE
    assert "Доставка" in " ".join(item.badges)


def test_parse_initial_data_url_encoded() -> None:
    state = {
        "catalog": {
            "items": [
                {
                    "id": 1234567890,
                    "title": "iPhone 13 128GB",
                    "priceDetailed": {"value": 38000},
                    "urlPath": "/moskva/telefony/iphone_13_1234567890",
                    "images": [{"url": "https://img.avito.st/x.jpg"}],
                    "description": "Идеал",
                    "sellerInfo": {"sellerType": "Частное лицо", "rating": 4.9, "count": 128},
                    "badges": [{"title": "Доставка"}],
                }
            ]
        }
    }
    encoded = urllib.parse.quote(json.dumps(state))
    html = "<html><script>window.__initialData__ = " + json.dumps(encoded) + ";</script></html>"
    documents = parse_initial_data(html)
    assert documents is not None
    items = items_from_json_documents(documents)
    assert len(items) == 1
    assert items[0].item_id == "1234567890"
    assert items[0].price == 38000
    assert items[0].seller_rating == 4.9
    assert items[0].seller_type is SellerType.PRIVATE


def test_parse_search_page_prefers_json() -> None:
    state = {"items": [{"id": 999999999, "title": "iPhone 14 Pro", "price": 80000}]}
    html = (
        '<html><script type="application/json" id="initial-data">'
        + json.dumps(state)
        + f"</script>{HTML_CARD}</html>"
    )
    page = parse_search_page(html, "https://www.avito.ru/moskva/telefony")
    assert page.source == "json"
    assert page.items[0].item_id == "999999999"
    assert page.is_captcha is False


def test_parse_search_page_falls_back_to_html() -> None:
    page = parse_search_page(f"<html>{HTML_CARD}</html>", "https://www.avito.ru/x")
    assert page.source == "html"
    assert page.items[0].item_id == "111222333"


def test_captcha_detection() -> None:
    assert detect_captcha("<html>Подтвердите, что запросы отправляли вы, не робот</html>")
    assert not detect_captcha(f"<html>{HTML_CARD}</html>")
    assert detect_captcha("blocked by firewall", status_code=403)


def test_price_and_rating_parsers() -> None:
    assert parse_price("38 000 ₽") == 38000
    assert parse_price({"value": 5000}) == 5000
    assert parse_price("договорная") is None
    assert parse_rating("4,9") == 4.9
    assert parse_reviews("1 234 отзыва") == 1234


def test_item_id_and_url() -> None:
    assert (
        extract_item_id("https://www.avito.ru/moskva/telefony/iphone_13_1234567890?cd=1")
        == "1234567890"
    )
    assert extract_item_id("1234567") == "1234567"
    assert build_item_url("123456", "/a/b_456") == "https://www.avito.ru/a/b_456"
    assert build_item_url("123456") == "https://www.avito.ru/123456"


def test_seller_type_and_badges() -> None:
    assert detect_seller_type("Компания «МТС»") is SellerType.COMPANY
    assert detect_seller_type("Частное лицо") is SellerType.PRIVATE
    assert detect_seller_type(None) is SellerType.UNKNOWN
    badges = extract_badges(["Авито Доставка", "Оплата частями"])
    assert "🚚 Доставка" in badges and "💳 Оплата частями" in badges


def test_sort_by_date_param() -> None:
    assert sort_by_date("https://www.avito.ru/moskva/telefony?f=1").endswith("s=104")


def test_headers_contain_browser_hints() -> None:
    headers = build_headers("https://www.avito.ru/moskva")
    assert headers["Accept-Language"].startswith("ru-RU")
    assert headers["Sec-Fetch-Mode"] == "navigate"
    assert headers["Referer"] == "https://www.avito.ru/moskva"


@pytest.mark.asyncio()
async def test_proxy_pool_round_robin_and_cooldown() -> None:
    pool = ProxyPool(["http://1.1.1.1:80", "http://2.2.2.2:80"], cooldown_sec=60)
    first = await pool.acquire()
    second = await pool.acquire()
    assert first is not None and second is not None
    assert {first.url, second.url} == {"http://1.1.1.1:80", "http://2.2.2.2:80"}

    await pool.mark_blocked(first.url, "http_403")
    third = await pool.acquire(exclude={second.url})
    assert third is None  # первый в cooldown, второй исключён явно

    snapshot = pool.snapshot()
    assert any(not item["available"] for item in snapshot)


def test_proxy_pool_empty() -> None:
    pool = ProxyPool([])
    assert pool.empty
    assert len(pool) == 0
