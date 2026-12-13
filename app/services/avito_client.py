"""HTTP-клиент и парсер Avito.

Особенности:
* TLS-имперсонация браузера через ``curl_cffi.requests.AsyncSession``;
* пул прокси с round-robin, cooldown после 403/429 и автоматическим
  повтором запроса через следующий прокси;
* двухступенчатый парсинг: embedded JSON (``window.__initialData__`` /
  ``<script type="application/json">``) -> CSS-селекторы
  ``[data-marker="item"]``;
* распознавание капчи/блокировки (``firewall``/``captcha``/HTTP 403).

Ключевые публичные методы:

    client = AvitoClient(settings)
    result = await client.search(search_url, limit=40)   # ParsedPage
    await client.close()
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final, cast
from urllib.parse import urljoin, urlparse

from app.config import Settings
from app.models import (
    AvitoItem,
    FetchResult,
    ParsedPage,
    SellerType,
    normalize_avito_url,
)
from app.utils.logging import get_logger
from app.utils.retry import async_retry
from bs4 import BeautifulSoup, Tag
from curl_cffi import requests as cffi_requests
from curl_cffi.const import CurlHttpVersion
from curl_cffi.requests import AsyncSession
from curl_cffi.requests.impersonate import BrowserTypeLiteral

log = get_logger(__name__)

AVITO_ORIGIN: Final[str] = "https://www.avito.ru"
ITEM_ID_RE: Final[re.Pattern[str]] = re.compile(r"_(\d{6,})(?:[?#/]|$)")
ITEM_URL_RE: Final[re.Pattern[str]] = re.compile(r"(?:^|/)(\d{6,})(?:[?#/]|$)")
PRICE_DIGITS_RE: Final[re.Pattern[str]] = re.compile(r"\d+")
RATING_RE: Final[re.Pattern[str]] = re.compile(r"(\d(?:[.,]\d)?)")
REVIEWS_RE: Final[re.Pattern[str]] = re.compile(r"(\d[\d\s\u00a0]*)\s*отз", flags=re.UNICODE)
CAPTCHA_MARKERS: Final[tuple[str, ...]] = (
    "firewall",
    "captcha",
    "подтвердите, что запросы отправляли вы",
    "доступ ограничен",
    "проверка того, что вы не робот",
    "blocked",
)
BLOCK_STATUSES: Final[frozenset[int]] = frozenset({403, 429, 503})

BADGE_RULES: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("🛡 Авито Гарантия", ("гарантия", "avito guarantee", "защита покупателя")),
    ("💳 Оплата частями", ("оплата частями", "рассрочка", "в кредит")),
    ("🚚 Доставка", ("доставка", "отправлю", "авито доставка", "dostavka")),
)


# --------------------------------------------------------------------------- #
#                              Пул прокси                                    #
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class ProxyState:
    """Состояние одного прокси."""

    url: str
    failures: int = 0
    cooldown_until: float = 0.0
    last_used: float = 0.0
    total_ok: int = 0
    total_fail: int = 0

    def available(self, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        return moment >= self.cooldown_until


class ProxyPool:
    """Round-robin пул прокси с cooldown для «проштрафившихся».

    :param proxies: список прокси в формате ``scheme://user:pass@host:port``.
    :param cooldown_sec: сколько секунд не использовать прокси после 403/429.
    """

    def __init__(self, proxies: Iterable[str] = (), cooldown_sec: int = 300) -> None:
        self._states: list[ProxyState] = [ProxyState(url=proxy) for proxy in dict.fromkeys(proxies)]
        self._index = 0
        self._cooldown = max(30, int(cooldown_sec))
        self._lock = asyncio.Lock()

    def __len__(self) -> int:
        return len(self._states)

    @property
    def empty(self) -> bool:
        return not self._states

    @property
    def urls(self) -> list[str]:
        return [state.url for state in self._states]

    async def acquire(self, exclude: set[str] | None = None) -> ProxyState | None:
        """Возвращает следующий живой прокси или ``None`` (идём напрямую)."""

        if not self._states:
            return None
        async with self._lock:
            now = time.monotonic()
            skipped = exclude or set()
            total = len(self._states)
            for offset in range(total):
                state = self._states[(self._index + offset) % total]
                if state.url in skipped:
                    continue
                if not state.available(now):
                    continue
                self._index = (self._index + offset + 1) % total
                state.last_used = now
                return state
            return None

    async def mark_ok(self, proxy: str) -> None:
        async with self._lock:
            for state in self._states:
                if state.url == proxy:
                    state.failures = 0
                    state.total_ok += 1
                    state.cooldown_until = 0.0
                    break

    async def mark_blocked(self, proxy: str, reason: str = "") -> None:
        async with self._lock:
            now = time.monotonic()
            for state in self._states:
                if state.url == proxy:
                    state.failures += 1
                    state.total_fail += 1
                    penalty = self._cooldown * min(state.failures, 4)
                    state.cooldown_until = now + penalty
                    log.warning(
                        "proxy.cooldown proxy=%s reason=%s failures=%s penalty=%ss",
                        _mask_proxy(proxy),
                        reason,
                        state.failures,
                        penalty,
                    )
                    break

    def reset(self, proxies: Iterable[str]) -> None:
        """Полностью заменяет пул (например, пользователь прислал новый список)."""

        self._states = [ProxyState(url=proxy) for proxy in dict.fromkeys(proxies)]
        self._index = 0

    def snapshot(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        return [
            {
                "proxy": _mask_proxy(state.url),
                "ok": state.total_ok,
                "fail": state.total_fail,
                "cooldown_left": max(0, int(state.cooldown_until - now)),
                "available": state.available(now),
            }
            for state in self._states
        ]


def _mask_proxy(proxy: str) -> str:
    """Скрывает логин/пароль прокси в логах и UI."""

    parsed = urlparse(proxy)
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    auth = "***@" if parsed.username else ""
    return f"{parsed.scheme}://{auth}{host}{port}"


# --------------------------------------------------------------------------- #
#                              Парсинг                                       #
# --------------------------------------------------------------------------- #

_INITIAL_DATA_RE: Final[re.Pattern[str]] = re.compile(
    r"window\.__initialData__\s*=\s*(?P<payload>\"(?:[^\"\\]|\\.)*\")\s*;",
    flags=re.DOTALL,
)
_JSON_SCRIPT_IDS: Final[tuple[str, ...]] = (
    "initial-data",
    "__NEXT_DATA__",
    "avito-initial-state",
    "initialState",
)


def extract_item_id(raw: str | None) -> str | None:
    """Достаёт числовой ID объявления из ``href`` или ``data-item-id``."""

    if not raw:
        return None
    candidate = raw.strip()
    if candidate.isdigit() and len(candidate) >= 6:
        return candidate
    match = ITEM_ID_RE.search(candidate) or ITEM_URL_RE.search(candidate)
    if match:
        return match.group(1)
    digits = re.findall(r"\d{6,}", candidate)
    return digits[-1] if digits else None


def build_item_url(item_id: str, raw_href: str | None = None) -> str:
    """Каноничная ссылка ``https://www.avito.ru/{id}`` (или полная из href)."""

    if raw_href:
        href = raw_href.strip()
        if href.startswith("/"):
            return urljoin(AVITO_ORIGIN, href)
        if href.startswith("http"):
            return href
    return f"{AVITO_ORIGIN}/{item_id}"


def parse_price(raw: Any) -> int | None:
    """``'38 000 ₽'`` / ``38000`` / ``{'value': 38000}`` -> ``38000``."""

    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        value = int(raw)
        return value if value > 0 else None
    if isinstance(raw, Mapping):
        for key in ("value", "price", "amount", "integer"):
            if key in raw:
                return parse_price(raw[key])
        return None
    text = str(raw)
    digits = PRICE_DIGITS_RE.findall(text.replace("\u00a0", " "))
    if not digits:
        return None
    value = int("".join(digits))
    return value if value > 0 else None


def parse_rating(raw: Any) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, int | float):
        value = float(raw)
        return value if 0.0 <= value <= 5.0 else None
    match = RATING_RE.search(str(raw).replace(",", "."))
    if not match:
        return None
    value = float(match.group(1))
    return value if 0.0 <= value <= 5.0 else None


def parse_reviews(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, int | float):
        return int(raw)
    match = REVIEWS_RE.search(str(raw).replace("\u00a0", " "))
    if match:
        return int(re.sub(r"\D", "", match.group(1)) or 0)
    digits = re.findall(r"\d+", str(raw))
    return int(digits[0]) if digits else None


def detect_seller_type(raw: str | None) -> SellerType:
    """``'Компания'`` -> ``SellerType.COMPANY``; ``'Частное лицо'`` -> PRIVATE."""

    if not raw:
        return SellerType.UNKNOWN
    text = raw.lower()
    if "частн" in text or "private" in text or "пользователь" in text:
        return SellerType.PRIVATE
    if (
        "компан" in text
        or "магазин" in text
        or "shop" in text
        or "company" in text
        or "бизнес" in text
    ):
        return SellerType.COMPANY
    return SellerType.UNKNOWN


def extract_badges(texts: Iterable[str]) -> list[str]:
    """Превращает текстовые бейджи в человекочитаемые метки."""

    joined = " ".join(text.lower() for text in texts if text)
    badges: list[str] = []
    for label, needles in BADGE_RULES:
        if any(needle in joined for needle in needles):
            badges.append(label)
    return badges


def _deep_find(node: Any, predicate: Any, max_depth: int = 12) -> list[Any]:
    """Рекурсивно собирает узлы, удовлетворяющие предикату (JSON-дерево)."""

    found: list[Any] = []
    stack: list[tuple[Any, int]] = [(node, 0)]
    while stack:
        current, depth = stack.pop()
        if depth > max_depth:
            continue
        if predicate(current):
            found.append(current)
        if isinstance(current, dict):
            stack.extend((value, depth + 1) for value in current.values())
        elif isinstance(current, list):
            stack.extend((value, depth + 1) for value in current)
    return found


def _looks_like_item(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    keys = set(node)
    has_id = bool({"id", "itemId", "item_id"} & keys)
    has_title = bool({"title"} & keys)
    has_price = bool({"price", "priceDetailed", "priceValue"} & keys)
    return has_id and (has_title or has_price)


def _json_item_to_model(node: Mapping[str, Any]) -> AvitoItem | None:
    raw_id = node.get("id") or node.get("itemId") or node.get("item_id")
    item_id = extract_item_id(str(raw_id)) if raw_id is not None else None
    if item_id is None:
        href = node.get("urlPath") or node.get("url") or ""
        item_id = extract_item_id(str(href))
    if item_id is None:
        return None

    title = str(node.get("title") or node.get("name") or "").strip()
    price_raw = node.get("priceDetailed") or node.get("price") or node.get("priceValue")
    price = parse_price(price_raw)

    url_raw = node.get("urlPath") or node.get("url")
    url = build_item_url(item_id, str(url_raw) if url_raw else None)

    image_url: str | None = None
    images = node.get("images") or node.get("image") or node.get("photos")
    if isinstance(images, Mapping):
        images = images.get("main") or images.get("urls")
    if isinstance(images, list) and images:
        first = images[0]
        if isinstance(first, Mapping):
            image_url = str(first.get("url") or first.get("640x480") or "") or None
        elif isinstance(first, str):
            image_url = first
    elif isinstance(images, str):
        image_url = images
    if image_url and image_url.startswith("//"):
        image_url = f"https:{image_url}"

    description = ""
    for key in ("description", "descriptionText", "body"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            description = value.strip()
            break

    seller_type = detect_seller_type(str(node.get("sellerType") or node.get("seller_type") or ""))
    if seller_type is SellerType.UNKNOWN:
        seller_info = node.get("sellerInfo") or node.get("seller") or {}
        if isinstance(seller_info, Mapping):
            seller_type = detect_seller_type(
                str(seller_info.get("sellerType") or seller_info.get("type") or "")
            )
            rating = parse_rating(seller_info.get("rating") or seller_info.get("sellerRating"))
            reviews = parse_reviews(seller_info.get("reviewsCount") or seller_info.get("count"))
        else:
            rating, reviews = None, None
    else:
        rating = parse_rating(node.get("sellerRating"))
        reviews = parse_reviews(node.get("sellerReviewsCount"))

    seller_id: str | None = None
    for key in ("sellerId", "seller_id", "sellerUserId"):
        if node.get(key) is not None:
            seller_id = str(node[key])
            break
    seller_name: str | None = None
    for key in ("sellerName", "seller_name"):
        if isinstance(node.get(key), str):
            seller_name = str(node[key])
            break

    badges_raw: list[str] = []
    for key in ("badges", "badge", "labels", "deliveryBadges"):
        value = node.get(key)
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, Mapping):
                    badges_raw.append(str(entry.get("title") or entry.get("text") or ""))
                elif isinstance(entry, str):
                    badges_raw.append(entry)
    badges = extract_badges(badges_raw)

    published_text = None
    for key in ("publishedText", "time", "publishedAt", "sortTimeStamp"):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            published_text = value.strip()
            break

    location = None
    geo = node.get("location")
    if isinstance(geo, Mapping):
        location = str(geo.get("name") or geo.get("city") or "") or None
    elif isinstance(geo, str):
        location = geo or None

    return AvitoItem(
        item_id=item_id,
        title=title,
        price=price,
        url=url,
        image_url=image_url or None,
        description=description,
        seller_rating=rating,
        reviews_count=reviews,
        seller_type=seller_type,
        badges=badges,
        published_text=published_text,
        location=location,
        seller_id=seller_id,
        seller_name=seller_name,
    )


def parse_initial_data(html: str) -> list[dict[str, Any]] | None:
    """Ищет и декодирует embedded JSON Avito.

    Поддерживаются:
    * ``window.__initialData__ = "\\u0026quot;...\\u0026quot;"`` (url-encoded JSON);
    * ``<script type="application/json" id="initial-data">`` и родственные.

    :return: список найденных JSON-документов (может быть пустым списком =
        «формат найден, но данных нет») или ``None``, если формат не найден.
    """

    documents: list[dict[str, Any]] = []

    for match in _INITIAL_DATA_RE.finditer(html):
        payload = match.group("payload")
        try:
            decoded = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if isinstance(decoded, str):
            decoded = _decode_avito_state(decoded)
        if isinstance(decoded, Mapping):
            documents.append(dict(decoded))

    soup = BeautifulSoup(html, "lxml")
    for script in soup.find_all("script", attrs={"type": "application/json"}):
        script_id = str(script.get("id") or "")
        if script_id and script_id not in _JSON_SCRIPT_IDS:
            continue
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(decoded, Mapping):
            documents.append(dict(decoded))

    return documents or None


def _decode_avito_state(raw: str) -> Any:
    """Декодирует JSON-строку Avito (часто url-encoded + HTML-escaped)."""

    import html as html_module
    from urllib.parse import unquote

    candidates = [raw, unquote(raw), html_module.unescape(raw), unquote(html_module.unescape(raw))]
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    return None


def items_from_json_documents(documents: Iterable[Mapping[str, Any]]) -> list[AvitoItem]:
    """Собирает объявления из всех найденных JSON-документов."""

    items: dict[str, AvitoItem] = {}
    for document in documents:
        for node in _deep_find(document, _looks_like_item):
            model = _json_item_to_model(node)
            if model is not None:
                items.setdefault(model.item_id, model)
    return list(items.values())


def _text_of(node: Tag | None) -> str:
    if node is None:
        return ""
    return " ".join(node.get_text(" ", strip=True).split())


def parse_html_items(html: str) -> list[AvitoItem]:
    """Fallback: CSS-парсинг блока ``[data-marker="item"]``."""

    soup = BeautifulSoup(html, "lxml")
    items: dict[str, AvitoItem] = {}
    for card in soup.select('[data-marker="item"]'):
        link = card.select_one('[itemprop="url"], a[data-marker="item-title"], a[href*="_"]')
        href = str(link.get("href")) if link is not None and link.get("href") else None
        item_id = extract_item_id(href) or extract_item_id(
            str(card.get("data-item-id") or card.get("id") or "")
        )
        if item_id is None:
            continue

        title = _text_of(card.select_one('[itemprop="name"], [data-marker="item-title"]'))
        if not title and link is not None:
            title = _text_of(link)

        price_meta = card.select_one('meta[itemprop="price"]')
        price: int | None
        if price_meta is not None:
            price = parse_price(price_meta.get("content"))
        else:
            price = parse_price(
                _text_of(card.select_one('[itemprop="price"], [data-marker="item-price"]'))
            )

        image: str | None = None
        image_node = card.select_one("img[src], img[data-src]")
        if image_node is not None:
            candidate = image_node.get("src") or image_node.get("data-src")
            if isinstance(candidate, str) and candidate.strip():
                image = candidate.strip()
                if image.startswith("//"):
                    image = f"https:{image}"

        description = _text_of(
            card.select_one('[class*="description"], [data-marker="item-description"]')
        )
        location = _text_of(card.select_one('[class*="geo"], [data-marker="item-location"]'))

        rating: float | None = None
        reviews: int | None = None
        seller_node = card.select_one('[data-marker="seller-info"], [class*="seller-info"]')
        seller_text = _text_of(seller_node)
        if seller_text:
            rating = parse_rating(seller_text)
            reviews = parse_reviews(seller_text)
        seller_link = card.select_one(
            'a[data-marker="seller-link"], a[href*="/brands/"], a[href*="/user/"]'
        )
        seller_href = (
            str(seller_link.get("href"))
            if seller_link is not None and seller_link.get("href")
            else ""
        )
        seller_id = None
        seller_match = re.search(r"(?:/user/|/brands/)([A-Za-z0-9_-]+)", seller_href)
        if seller_match:
            seller_id = seller_match.group(1)

        badge_texts = [
            _text_of(node) for node in card.select('[class*="badge"], [data-marker*="badge"]')
        ]
        badges = extract_badges(badge_texts)

        published_text = (
            _text_of(card.select_one('[data-marker="item-date"], [class*="date"]')) or None
        )

        seller_type = SellerType.UNKNOWN
        if seller_text:
            seller_type = detect_seller_type(seller_text)
        if seller_type is SellerType.UNKNOWN:
            if seller_node is not None and seller_node.select_one(
                '[class*="company"], [data-marker*="company"]'
            ):
                seller_type = SellerType.COMPANY
            elif seller_id is not None or re.search(r"/user/", seller_href):
                seller_type = SellerType.PRIVATE

        items.setdefault(
            item_id,
            AvitoItem(
                item_id=item_id,
                title=title,
                price=price,
                url=build_item_url(item_id, href),
                image_url=image,
                description=description,
                seller_rating=rating,
                reviews_count=reviews,
                seller_type=seller_type,
                badges=badges,
                published_text=published_text,
                location=location or None,
                seller_id=seller_id,
            ),
        )
    return list(items.values())


def detect_captcha(html: str, status_code: int = 200) -> bool:
    """Определяет страницу-заглушку антибота/капчу."""

    lowered = html.lower()
    if status_code in BLOCK_STATUSES:
        return True
    if '[data-marker="item"]' in lowered:
        return False
    hits = sum(1 for marker in CAPTCHA_MARKERS if marker in lowered)
    return hits >= 1 and len(html) < 200_000


def parse_search_page(html: str, url: str, status_code: int = 200) -> ParsedPage:
    """Полный разбор страницы выдачи: JSON -> HTML -> капча."""

    documents = parse_initial_data(html)
    if documents:
        items = items_from_json_documents(documents)
        if items:
            return ParsedPage(
                url=url,
                items=items,
                total_count=extract_total_count(documents),
                source="json",
                is_captcha=False,
            )

    html_items = parse_html_items(html)
    if html_items:
        return ParsedPage(
            url=url,
            items=html_items,
            total_count=extract_total_count_from_html(html),
            source="html",
            is_captcha=False,
        )

    return ParsedPage(
        url=url,
        items=[],
        total_count=None,
        source="unknown",
        is_captcha=detect_captcha(html, status_code),
    )


def extract_total_count(documents: Iterable[Mapping[str, Any]]) -> int | None:
    for document in documents:
        for node in _deep_find(document, lambda n: isinstance(n, Mapping) and "totalCount" in n):
            value = node.get("totalCount")
            if isinstance(value, int | float):
                return int(value)
            if isinstance(value, str) and value.isdigit():
                return int(value)
        for node in _deep_find(document, lambda n: isinstance(n, Mapping) and "count" in n):
            value = node.get("count")
            if isinstance(value, int | float) and 0 < int(value) < 1_000_000:
                return int(value)
    return None


def extract_total_count_from_html(html: str) -> int | None:
    soup = BeautifulSoup(html, "lxml")
    node = soup.select_one('[data-marker="page-title/count"], [class*="page-title-count"]')
    if node is None:
        return None
    digits = re.findall(r"\d+", node.get_text(" ", strip=True).replace("\u00a0", ""))
    return int(digits[0]) if digits else None


# --------------------------------------------------------------------------- #
#                               Клиент                                       #
# --------------------------------------------------------------------------- #


def build_headers(referer: str | None = None) -> dict[str, str]:
    """Актуальные заголовки обычного Chrome на Windows."""

    headers = {
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,image/apng,*/*;q=0.8"
        ),
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept-Encoding": "gzip, deflate, br, zstd",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Sec-CH-UA": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": '"Windows"',
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin" if referer else "none",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
        "Priority": "u=0, i",
    }
    if referer:
        headers["Referer"] = referer
    return headers


def sort_by_date(url: str) -> str:
    """Гарантирует ``s=104`` (свежие первыми)."""

    return normalize_avito_url(url)


class AvitoClient:
    """Асинхронный клиент Avito с прокси-пулом и ретраями."""

    def __init__(
        self,
        settings: Settings,
        *,
        proxies: Iterable[str] | None = None,
        session: AsyncSession | None = None,
    ) -> None:
        self.settings = settings
        pool = list(proxies) if proxies is not None else list(settings.proxy_list)
        self.proxy_pool = ProxyPool(pool, cooldown_sec=settings.proxy_cooldown_sec)
        self._session = session
        self._owns_session = session is None
        self._last_request_at = 0.0
        self._request_lock = asyncio.Lock()
        self.requests_total = 0
        self.requests_failed = 0
        self.captcha_total = 0

    # ------------------------------------------------------------------ #
    async def _get_session(self) -> AsyncSession:
        if self._session is None:
            fingerprint = cast(BrowserTypeLiteral, self.settings.avito_impersonate)
            self._session = AsyncSession(
                impersonate=fingerprint,
                timeout=self.settings.avito_timeout,
                max_clients=max(4, self.settings.worker_max_concurrent_searches * 2),
                http_version=CurlHttpVersion.V2_0,
            )
            self._owns_session = True
            log.info(
                "avito.session.created impersonate=%s proxies=%s",
                self.settings.avito_impersonate,
                len(self.proxy_pool),
            )
        return self._session

    async def close(self) -> None:
        if self._session is not None and self._owns_session:
            try:
                await self._session.close()
            except Exception as exc:  # noqa: BLE001 - закрытие не должно падать
                log.debug("avito.session.close_failed error=%s", exc)
        self._session = None

    async def __aenter__(self) -> AvitoClient:
        await self._get_session()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    # ------------------------------------------------------------------ #
    async def _throttle(self) -> None:
        """Случайная пауза между запросами (антифрод-вежливость)."""

        minimum = self.settings.avito_request_delay_min
        maximum = max(minimum, self.settings.avito_request_delay_max)
        async with self._request_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_at
            delay = random.uniform(minimum, maximum) - elapsed
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_request_at = time.monotonic()

    async def fetch(self, url: str, referer: str | None = None) -> FetchResult:
        """Загружает страницу с ретраями, ротацией прокси и обработкой блокировок."""

        target = sort_by_date(url)
        started = time.monotonic()
        chosen_proxy: str | None = None

        async def _attempt() -> FetchResult:
            nonlocal chosen_proxy
            await self._throttle()
            session = await self._get_session()
            state = await self.proxy_pool.acquire()
            chosen_proxy = state.url if state is not None else None
            try:
                response = await session.get(
                    target,
                    headers=build_headers(referer),
                    proxy=chosen_proxy,
                    impersonate=cast(BrowserTypeLiteral, self.settings.avito_impersonate),
                    allow_redirects=True,
                    timeout=self.settings.avito_timeout,
                )
            except cffi_requests.exceptions.ProxyError:
                if chosen_proxy is not None:
                    await self.proxy_pool.mark_blocked(chosen_proxy, "proxy_error")
                raise
            except cffi_requests.exceptions.RequestException as exc:
                self.requests_failed += 1
                raise ConnectionError(f"avito request failed: {exc}") from exc

            status = int(response.status_code)
            text = response.text or ""
            elapsed_ms = int((time.monotonic() - started) * 1000)
            if status in BLOCK_STATUSES:
                if chosen_proxy is not None:
                    await self.proxy_pool.mark_blocked(chosen_proxy, f"http_{status}")
                if status == 429 or status == 403:
                    self.captcha_total += 1
                raise _BlockedResponse(status_code=status, url=target, body=text[:500])
            if status >= 500:
                if chosen_proxy is not None:
                    await self.proxy_pool.mark_blocked(chosen_proxy, f"http_{status}")
                raise ConnectionError(f"avito server error: HTTP {status}")

            if detect_captcha(text, status) and not parse_html_items(text):
                self.captcha_total += 1
                if chosen_proxy is not None:
                    await self.proxy_pool.mark_blocked(chosen_proxy, "captcha")
                raise _BlockedResponse(status_code=status, url=target, body=text[:500])

            if chosen_proxy is not None:
                await self.proxy_pool.mark_ok(chosen_proxy)
            self.requests_total += 1
            return FetchResult(
                url=target,
                status_code=status,
                text=text,
                proxy=chosen_proxy,
                elapsed_ms=elapsed_ms,
            )

        def _should_retry(exc: BaseException) -> bool:
            if isinstance(exc, _BlockedResponse):
                return True
            if isinstance(exc, cffi_requests.exceptions.ProxyError):
                return True
            return isinstance(exc, ConnectionError | asyncio.TimeoutError | OSError)

        def _retry_hint(exc: BaseException) -> float | None:
            if isinstance(exc, _BlockedResponse) and exc.status_code == 429:
                return max(5.0, float(self.settings.avito_request_delay_max) * 2)
            if isinstance(exc, _BlockedResponse):
                return random.uniform(2.0, 6.0)
            return None

        last_error: BaseException | None = None
        try:
            return await async_retry(
                _attempt,
                retries=self.settings.avito_retries,
                base_delay=2.0,
                max_delay=45.0,
                retryable_exceptions=(
                    ConnectionError,
                    asyncio.TimeoutError,
                    OSError,
                    _BlockedResponse,
                    cffi_requests.exceptions.ProxyError,
                ),
                should_retry=_should_retry,
                retry_after=_retry_hint,
                operation=f"avito.fetch {target}",
            )
        except BaseException as exc:  # noqa: BLE001 - конвертируем в AvitoError ниже
            last_error = exc

        self.requests_failed += 1
        if isinstance(last_error, _BlockedResponse):
            raise AvitoBlockedError(
                f"Avito заблокировал запрос (HTTP {last_error.status_code}). "
                "Попробуйте позже или добавьте прокси.",
                status_code=last_error.status_code,
                url=target,
            ) from last_error
        raise AvitoRequestError(f"Не удалось загрузить {target}: {last_error}") from last_error

    # ------------------------------------------------------------------ #
    async def search(self, url: str, *, limit: int = 50) -> ParsedPage:
        """Загружает выдачу и парсит её (JSON -> HTML)."""

        result = await self.fetch(url)
        page = parse_search_page(result.text, result.url, result.status_code)
        if limit > 0 and len(page.items) > limit:
            trimmed = page.model_copy(update={"items": page.items[:limit]})
            log.debug(
                "avito.search.trimmed url=%s total=%s limit=%s", result.url, len(page.items), limit
            )
            return trimmed
        if page.is_captcha:
            self.captcha_total += 1
            raise AvitoBlockedError(
                "Avito вернул страницу проверки (капча). Попробуйте позже или смените прокси.",
                status_code=result.status_code,
                url=result.url,
            )
        log.info(
            "avito.search.done url=%s items=%s source=%s proxy=%s elapsed=%sms",
            result.url,
            len(page.items),
            page.source,
            _mask_proxy(result.proxy) if result.proxy else "direct",
            result.elapsed_ms,
        )
        return page

    # ------------------------------------------------------------------ #
    async def check_proxy(
        self, proxy: str, timeout: float | None = None
    ) -> tuple[bool, int | None, str]:
        """Проверяет прокси запросом к Avito.

        :return: ``(ok, latency_ms, message)``
        """

        session = await self._get_session()
        started = time.monotonic()
        try:
            response = await session.get(
                f"{AVITO_ORIGIN}/robots.txt",
                headers=build_headers(),
                proxy=proxy,
                impersonate=cast(BrowserTypeLiteral, self.settings.avito_impersonate),
                timeout=timeout or min(self.settings.avito_timeout, 20.0),
            )
        except Exception as exc:  # noqa: BLE001 - это диагностика
            await self.proxy_pool.mark_blocked(proxy, "check_failed")
            return False, None, f"{type(exc).__name__}: {exc}"
        latency = int((time.monotonic() - started) * 1000)
        if response.status_code in BLOCK_STATUSES:
            await self.proxy_pool.mark_blocked(proxy, f"http_{response.status_code}")
            return False, latency, f"HTTP {response.status_code}"
        await self.proxy_pool.mark_ok(proxy)
        return True, latency, f"HTTP {response.status_code}"

    def update_proxies(self, proxies: Iterable[str]) -> None:
        self.proxy_pool.reset(proxies)
        log.info("avito.proxies.updated count=%s", len(self.proxy_pool))


class _BlockedResponse(Exception):
    """Внутренняя ошибка «нас заблокировали» (для retry)."""

    def __init__(self, status_code: int, url: str, body: str = "") -> None:
        super().__init__(f"blocked: HTTP {status_code} for {url}")
        self.status_code = status_code
        self.url = url
        self.body = body


class AvitoError(Exception):
    """Базовая ошибка клиента Avito."""


class AvitoBlockedError(AvitoError):
    """Avito вернул 403/429/капчу."""

    def __init__(self, message: str, *, status_code: int = 403, url: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.url = url


class AvitoRequestError(AvitoError):
    """Сетевая/серверная ошибка Avito."""
