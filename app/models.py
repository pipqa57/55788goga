"""Модели данных: Pydantic v2 (валидация) + dataclasses (DTO).

Pydantic-модели используются там, где приходят «грязные» внешние данные
(Avito, пользовательский ввод, JSON из БД). Dataclasses — для внутренних
DTO и результатов.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any, Final, Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

AVITO_HOSTS: Final[frozenset[str]] = frozenset({"avito.ru", "www.avito.ru", "m.avito.ru"})
SORT_BY_DATE_PARAM: Final[str] = "s"
SORT_BY_DATE_VALUE: Final[str] = "104"


def utcnow() -> datetime:
    """Текущее время в UTC (timezone-aware)."""

    return datetime.now(tz=UTC)


def to_unix(value: datetime | None) -> int | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return int(value.timestamp())


def from_unix(value: int | float | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(float(value), tz=UTC)


class SellerType(str, Enum):
    """Тип продавца."""

    PRIVATE = "private"
    COMPANY = "company"
    UNKNOWN = "unknown"

    @property
    def label(self) -> str:
        return {
            SellerType.PRIVATE: "частное лицо",
            SellerType.COMPANY: "компания",
            SellerType.UNKNOWN: "неизвестно",
        }[self]


class DealStatus(str, Enum):
    """Итоговый вердикт анализа объявления."""

    DEAL = "deal"
    NOT_INITIALIZED = "not_initialized"
    DUPLICATE = "duplicate"
    NO_PRICE = "no_price"
    STOP_WORD = "stop_word"
    BLACKLISTED = "blacklisted"
    ACCESSORY = "accessory"
    SELLER_RATING = "seller_rating"
    SELLER_TYPE = "seller_type"
    PRICE_TOO_HIGH = "price_too_high"
    PRICE_DROP_TOO_SMALL = "price_drop_too_small"


# --------------------------------------------------------------------------- #
#                          Нормализация ссылок Avito                          #
# --------------------------------------------------------------------------- #


def normalize_avito_url(raw_url: str) -> str:
    """Нормализует ссылку на поиск Avito.

    * ``m.avito.ru`` / ``www.avito.ru`` -> ``www.avito.ru``;
    * удаляет трекинг (``utm_*``, ``slocationId``, ``context``, ``cd`` и пр.);
    * принудительно оставляет ``s=104`` (сортировка по дате, свежие первыми).

    :raises ValueError: если ссылка не похожа на поиск Avito.
    """

    candidate = (raw_url or "").strip()
    if not candidate:
        raise ValueError("Пустая ссылка")
    if not candidate.startswith(("http://", "https://")):
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    if host not in AVITO_HOSTS:
        raise ValueError("Ссылка должна вести на avito.ru или m.avito.ru")
    if not parsed.path or parsed.path == "/":
        raise ValueError("Нужна ссылка на результаты поиска, а не на главную страницу")

    keep_params: list[tuple[str, str]] = []
    dropped_prefixes = ("utm_",)
    dropped_keys = {
        "slocationid",
        "locationid",
        "context",
        "cd",
        "s",
        "p",
        "q",
        "guests",
        "from",
        "ref",
        "souce",
        "source",
        "nm",
    }
    for key, value in parse_qsl(parsed.query, keep_blank_values=False):
        lower = key.lower()
        if lower == SORT_BY_DATE_PARAM:
            continue
        if lower in dropped_keys:
            continue
        if any(lower.startswith(prefix) for prefix in dropped_prefixes):
            continue
        keep_params.append((key, value))

    keep_params.append((SORT_BY_DATE_PARAM, SORT_BY_DATE_VALUE))
    new_query = urlencode(keep_params, doseq=True)

    return urlunparse(
        (
            "https",
            "www.avito.ru",
            parsed.path.rstrip("/") or "/",
            "",
            new_query,
            "",
        )
    )


class SearchTask(BaseModel):
    """Поиск Avito, настроенный пользователем."""

    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    id: int | None = None
    user_id: int
    target_chat_id: int | None = None
    title: str = Field(min_length=1, max_length=120)
    url: str
    max_price: int | None = Field(default=None, ge=1_000, le=10_000_000)
    discount_pct: float = Field(default=10.0, ge=0.0, le=90.0)
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    only_private: bool = False
    is_active: bool = True
    is_initialized: bool = False
    created_at: datetime = Field(default_factory=utcnow)

    @field_validator("url")
    @classmethod
    def _normalize_url(cls, value: str) -> str:
        return normalize_avito_url(value)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Название поиска не может быть пустым")
        return cleaned

    @field_validator("target_chat_id")
    @classmethod
    def _check_chat_id(cls, value: int | None) -> int | None:
        if value is None:
            return None
        # Телеграм-ID чатов: -100xxxxxxxxxx (супергруппы/каналы) или -xxxxxxxxx (группы)
        if value == 0:
            raise ValueError("chat_id не может быть 0")
        return value

    @property
    def notify_chat_id(self) -> int:
        """Куда слать уведомления: привязанный чат или личка владельца."""

        return self.target_chat_id if self.target_chat_id is not None else self.user_id

    @property
    def has_price_filter(self) -> bool:
        return self.max_price is not None or self.discount_pct > 0


class ModelPriceRule(BaseModel):
    """Индивидуальный лимит цены для модели/памяти (таблица «Цены по моделям»)."""

    model_config = ConfigDict(
        from_attributes=True, str_strip_whitespace=True, protected_namespaces=()
    )

    id: int | None = None
    user_id: int
    model_key: str = Field(min_length=2, max_length=64)
    max_price: int = Field(ge=500, le=10_000_000)

    @field_validator("model_key")
    @classmethod
    def _normalize_key(cls, value: str) -> str:
        """Храним ключ модели БЕЗ памяти, чтобы правило вида «iPhone 13 → 40 000»
        действовало на все версии. Память учитывается отдельным правилом."""

        from app.services.deal_analyzer import model_without_storage, normalize_model_key

        normalized = normalize_model_key(value)
        if not normalized:
            raise ValueError("Не удалось распознать модель iPhone")
        return model_without_storage(normalized)


class SeenItem(BaseModel):
    """Уже виденное объявление (дедупликация + трекинг падения цены)."""

    model_config = ConfigDict(from_attributes=True)

    item_id: str
    search_id: int
    price: int
    url: str
    first_seen_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class UserSettings(BaseModel):
    """Настройки пользователя по умолчанию."""

    model_config = ConfigDict(from_attributes=True)

    user_id: int
    stop_words: list[str] = Field(default_factory=list)
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    check_interval_sec: int = Field(default=180, ge=30, le=86_400)
    notify_price_drop: bool = True
    proxy_pool: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    # --- сериализация для SQLite -----------------------------------------
    @field_validator("stop_words", mode="before")
    @classmethod
    def _words(cls, value: Any) -> Any:
        return _coerce_str_list(value)

    @field_validator("proxy_pool", mode="before")
    @classmethod
    def _proxies(cls, value: Any) -> Any:
        return _coerce_str_list(value)

    def stop_words_json(self) -> str:
        return json.dumps(self.stop_words, ensure_ascii=False)

    def proxy_pool_json(self) -> str:
        return json.dumps(self.proxy_pool, ensure_ascii=False)


def _coerce_str_list(value: Any) -> Any:
    """Принимает список, JSON-строку или строку через запятую."""

    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        return [chunk.strip() for chunk in stripped.split(",") if chunk.strip()]
    if isinstance(value, list | tuple | set):
        return [str(item).strip() for item in value if str(item).strip()]
    return value


# --------------------------------------------------------------------------- #
#                              Avito: объявление                              #
# --------------------------------------------------------------------------- #


class AvitoItem(BaseModel):
    """Нормализованное объявление Avito."""

    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True)

    item_id: str = Field(min_length=1)
    title: str = Field(default="", max_length=500)
    price: int | None = Field(default=None, ge=0)
    url: str = ""
    image_url: str | None = None
    description: str = ""
    seller_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    reviews_count: int | None = Field(default=None, ge=0)
    seller_type: SellerType = SellerType.UNKNOWN
    badges: list[str] = Field(default_factory=list)
    published_text: str | None = None
    location: str | None = None
    seller_id: str | None = None
    seller_name: str | None = None

    # --- производные ------------------------------------------------------
    @property
    def has_price(self) -> bool:
        return self.price is not None and self.price > 0

    @property
    def searchable_text(self) -> str:
        """Текст, по которому ищутся стоп-слова и модель."""

        return " ".join(filter(None, (self.title, self.description))).lower()

    @property
    def is_private(self) -> bool:
        return self.seller_type is SellerType.PRIVATE

    def canonical_url(self) -> str:
        """Ссылка вида ``https://www.avito.ru/{id}`` (или сохранённая полная)."""

        if self.url:
            return self.url
        return f"https://www.avito.ru/{self.item_id}"


class ParsedPage(BaseModel):
    """Результат парсинга страницы выдачи."""

    model_config = ConfigDict(str_strip_whitespace=True)

    url: str
    items: list[AvitoItem] = Field(default_factory=list)
    total_count: int | None = None
    source: Literal["json", "html", "unknown"] = "unknown"
    is_captcha: bool = False


class DealEvaluation(BaseModel):
    """Вердикт по объявлению."""

    model_config = ConfigDict(str_strip_whitespace=True, protected_namespaces=())

    item: AvitoItem
    status: DealStatus
    is_deal: bool
    reason: str = ""
    model_key: str | None = None
    model_name: str | None = None
    storage_gb: int | None = None
    matched_rule_price: int | None = None
    market_median: int | None = None
    discount_pct: float | None = None
    previous_price: int | None = None
    price_drop_pct: float | None = None
    is_new: bool = True

    @property
    def price(self) -> int | None:
        return self.item.price

    @property
    def model_label(self) -> str:
        if not self.model_name:
            return "не распознано"
        if self.storage_gb is None:
            return self.model_name
        return f"{self.model_name} {format_storage(self.storage_gb)}"


def format_storage(gb: int | None) -> str:
    """128 -> '128 ГБ', 1024 -> '1 ТБ'."""

    if gb is None:
        return "—"
    if gb >= 1024:
        return f"{gb // 1024} ТБ"
    return f"{gb} ГБ"


def format_price(price: int | None) -> str:
    """38000 -> '38 000 ₽'."""

    if price is None:
        return "—"
    return f"{price:,}".replace(",", " ") + " ₽"


# --------------------------------------------------------------------------- #
#                                   DTO                                       #
# --------------------------------------------------------------------------- #


@dataclass(slots=True, frozen=True)
class FetchResult:
    """Результат HTTP-запроса к Avito (tело + метаданные)."""

    url: str
    status_code: int
    text: str
    proxy: str | None = None
    elapsed_ms: int = 0
    from_cache: bool = False

    @property
    def ok(self) -> bool:
        return self.status_code == 200

    @property
    def is_blocked(self) -> bool:
        return self.status_code in {403, 429}


@dataclass(slots=True)
class SearchRunResult:
    """Итог одного прогона поиска воркером."""

    search_id: int
    user_id: int
    fetched: int = 0
    fresh: int = 0
    deals: int = 0
    notified: int = 0
    errors: int = 0
    captcha: bool = False
    started_at: datetime = field(default_factory=utcnow)
    finished_at: datetime | None = None

    def finish(self) -> SearchRunResult:
        self.finished_at = utcnow()
        return self

    @property
    def duration_sec(self) -> float:
        end = self.finished_at or utcnow()
        return max(0.0, (end - self.started_at).total_seconds())


@dataclass(slots=True, frozen=True)
class ModelInfo:
    """Распознанная модель iPhone."""

    key: str
    name: str
    storage_gb: int | None
    generation: int | None
    modifiers: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        if self.storage_gb is None:
            return self.name
        return f"{self.name} {format_storage(self.storage_gb)}"


@dataclass(slots=True, frozen=True)
class NotificationPayload:
    """Готовое к отправке уведомление (текст уже экранирован)."""

    chat_id: int
    html: str
    photo_url: str | None = None
    callback_item_id: str | None = None
    callback_search_id: int | None = None


@dataclass(slots=True, frozen=True)
class BlacklistEntry:
    """Запись ЧС: модель и/или конкретный продавец."""

    id: int
    user_id: int
    model_key: str | None = None
    seller_key: str | None = None
    comment: str = ""
    created_at: datetime = field(default_factory=utcnow)


SearchStatus = Literal["🟢", "⏸"]
