"""Конфигурация приложения (pydantic-settings v2).

Все значения читаются из окружения / файла ``.env``. Списочные значения
(``ADMIN_IDS``, ``PROXY_LIST``) можно задавать как через запятую, так и
построчно — см. :file:`.env.example`.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Final
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{20,}$")
SUPPORTED_PROXY_SCHEMES: Final[frozenset[str]] = frozenset(
    {"http", "https", "socks4", "socks4a", "socks5", "socks5h"}
)


def _split_list(raw: str) -> list[str]:
    """Разбивает строку на элементы по запятым/точкам с запятой/переводам строк."""

    normalized = raw.replace(";", "\n").replace(",", "\n")
    return [chunk.strip() for chunk in normalized.splitlines() if chunk.strip()]


def normalize_proxy(value: str) -> str:
    """Приводит прокси-строку к виду ``scheme://[user:pass@]host:port``."""

    candidate = value.strip()
    if not candidate:
        raise ValueError("empty proxy entry")
    if "://" not in candidate:
        candidate = f"http://{candidate}"
    parsed = urlparse(candidate)
    if parsed.scheme not in SUPPORTED_PROXY_SCHEMES:
        raise ValueError(
            f"unsupported proxy scheme {parsed.scheme!r}; "
            f"allowed: {', '.join(sorted(SUPPORTED_PROXY_SCHEMES))}"
        )
    if not parsed.hostname or parsed.port is None:
        raise ValueError(f"proxy must contain host and port: {value!r}")
    if not 0 < parsed.port < 65536:
        raise ValueError(f"proxy port out of range: {value!r}")
    return candidate


class Settings(BaseSettings):
    """Типизированные настройки, читаемые из ``.env`` / окружения."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        validate_default=True,
    )

    # --- Telegram ---------------------------------------------------------
    bot_token: SecretStr = Field(..., description="Токен бота от @BotFather")
    admin_ids: Annotated[list[int], NoDecode] = Field(
        default_factory=list,
        description="ID пользователей с доступом; пусто = доступен всем",
    )
    telegram_api_timeout: float = Field(default=30.0, ge=5.0, le=120.0)

    # --- Планировщик ------------------------------------------------------
    default_check_interval: int = Field(
        default=180,
        ge=30,
        le=86_400,
        description="Интервал проверки по умолчанию, секунды",
    )
    worker_idle_sleep: float = Field(default=3.0, ge=0.5, le=60.0)
    worker_max_concurrent_searches: int = Field(default=3, ge=1, le=10)
    worker_max_concurrent_notifications: int = Field(default=2, ge=1, le=10)
    max_items_per_search: int = Field(default=50, ge=5, le=200)
    notify_initial_items: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Сколько лучших объявлений прислать при первом прогоне поиска",
    )
    price_drop_threshold_pct: float = Field(default=5.0, ge=1.0, le=50.0)
    default_discount_pct: float = Field(default=10.0, ge=0.0, le=90.0)
    stale_search_days: int = Field(default=30, ge=1, le=3650)

    # --- Avito ------------------------------------------------------------
    avito_timeout: float = Field(default=25.0, ge=5.0, le=120.0)
    avito_retries: int = Field(default=3, ge=0, le=10)
    avito_impersonate: str = Field(default="chrome124")
    avito_request_delay_min: float = Field(default=0.8, ge=0.0, le=30.0)
    avito_request_delay_max: float = Field(default=2.5, ge=0.0, le=60.0)
    proxy_cooldown_sec: int = Field(default=300, ge=30, le=3600)

    # --- Сеть / прокси ----------------------------------------------------
    proxy_list: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description="Пул прокси; формат scheme://user:pass@host:port",
    )

    # --- Хранилище / логи -------------------------------------------------
    db_path: Path = Field(default=Path("data/bot.db"))
    log_file: str = Field(default="logs/bot.log")
    log_level: str = Field(default="INFO")

    # ----------------------------- validators -----------------------------
    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_admin_ids(cls, value: Any) -> Any:
        if value is None or value == "":
            return []
        if isinstance(value, str):
            result: list[int] = []
            for chunk in _split_list(value):
                try:
                    result.append(int(chunk))
                except ValueError as exc:
                    raise ValueError(
                        f"ADMIN_IDS must be numeric Telegram IDs, got {chunk!r}"
                    ) from exc
            return result
        if isinstance(value, list | tuple | set):
            return [int(item) for item in value]
        return value

    @field_validator("proxy_list", mode="before")
    @classmethod
    def _parse_proxies(cls, value: Any) -> Any:
        if value is None or value == "":
            return []
        raw_items: list[str]
        if isinstance(value, str):
            raw_items = _split_list(value)
        elif isinstance(value, list | tuple | set):
            raw_items = [str(item) for item in value]
        else:
            return value
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in raw_items:
            proxy = normalize_proxy(raw)
            if proxy not in seen:
                seen.add(proxy)
                normalized.append(proxy)
        return normalized

    @field_validator("bot_token")
    @classmethod
    def _check_token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value().strip()
        if not TOKEN_RE.match(token):
            raise ValueError("BOT_TOKEN has invalid format (expected '<digits>:<token>')")
        return SecretStr(token)

    @field_validator("db_path")
    @classmethod
    def _check_db_path(cls, value: Path) -> Path:
        if value.suffix != ".db":
            return value.with_suffix(".db")
        return value

    @field_validator("log_level")
    @classmethod
    def _check_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"invalid LOG_LEVEL: {value!r}")
        return level

    @model_validator(mode="after")
    def _check_delays(self) -> Settings:
        if self.avito_request_delay_max < self.avito_request_delay_min:
            raise ValueError("AVITO_REQUEST_DELAY_MAX must be >= AVITO_REQUEST_DELAY_MIN")
        return self

    def __init__(self, **values: Any) -> None:
        # Явный ``__init__`` нужен, чтобы mypy не требовал передавать
        # ``bot_token`` в каждом ``Settings(...)`` в тестах.
        super().__init__(**values)

    # ----------------------------- helpers --------------------------------
    @property
    def token(self) -> str:
        return self.bot_token.get_secret_value()

    @property
    def access_is_restricted(self) -> bool:
        return bool(self.admin_ids)

    def is_admin(self, user_id: int) -> bool:
        """Пустой ``ADMIN_IDS`` означает «бот доступен всем»."""

        return not self.admin_ids or user_id in self.admin_ids

    def ensure_directories(self) -> None:
        """Создаёт каталоги под БД и логи (вызывается при старте)."""

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        log_path = Path(self.log_file)
        if log_path.parent and str(log_path.parent) not in {"", "."}:
            log_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Возвращает закешированный экземпляр настроек."""

    return Settings()


def reset_settings_cache() -> None:
    """Сбрасывает кеш (используется в тестах)."""

    get_settings.cache_clear()
