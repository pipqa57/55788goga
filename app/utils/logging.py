"""Структурированное логирование: stdout + файл с ротацией.

Формат строки намеренно похож на logfmt, чтобы его можно было грепать:

    2026-01-01T10:00:00+0000 | INFO     | app.services.worker | run.search | search_id=12 items=40 ...

Использование:

    from app.utils.logging import setup_logging, get_logger

    setup_logging(level="INFO", log_file="logs/bot.log")
    log = get_logger(__name__)
    log.info("run.search search_id=%s items=%s", search_id, len(items))
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path
from typing import Final

LOG_FORMAT: Final[str] = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT: Final[str] = "%Y-%m-%dT%H:%M:%S%z"
ROOT_LOGGER_NAME: Final[str] = "avito_bot"

_configured: bool = False
_extra_handlers: list[logging.Handler] = []


class _MaxLevelFilter(logging.Filter):
    """Пропускает записи строго ниже указанного уровня (для stdout)."""

    def __init__(self, max_level: int) -> None:
        super().__init__()
        self._max_level = max_level

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno < self._max_level


class _DynamicStdoutHandler(logging.StreamHandler):
    """StreamHandler, который всегда пишет в актуальный sys.stdout.

    Это важно для pytest/CLI, где stdout перехватывается и подменяется.
    """

    def __init__(self) -> None:
        super().__init__(stream=sys.stdout)

    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stdout
        super().emit(record)


def _truthy(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _build_file_handler(log_file: str) -> logging.Handler:
    path = Path(log_file)
    if path.parent and str(path.parent) not in {"", "."}:
        path.parent.mkdir(parents=True, exist_ok=True)
    max_bytes = int(os.getenv("LOG_MAX_BYTES", "10485760"))
    backups = int(os.getenv("LOG_BACKUP_COUNT", "5"))
    handler = logging.handlers.RotatingFileHandler(
        filename=str(path),
        maxBytes=max_bytes,
        backupCount=backups,
        encoding="utf-8",
    )
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
    return handler


def setup_logging(
    level: str = "INFO",
    log_file: str | None = "logs/bot.log",
    force: bool = False,
) -> logging.Logger:
    """Инициализирует корневой логгер приложения (идемпотентно).

    :param level: уровень логирования для stdout (DEBUG/INFO/...).
    :param log_file: путь к файлу лога; ``None`` или пустая строка отключают файл.
    :param force: пересоздать обработчики, даже если логгер уже настроен.
    :return: корневой логгер приложения ``avito_bot``.
    """

    global _configured

    logger = logging.getLogger(ROOT_LOGGER_NAME)
    if _configured and not force:
        return logger

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    for handler in _extra_handlers:
        handler.close()
    _extra_handlers.clear()

    numeric_level = logging.getLevelName(level.strip().upper())
    if not isinstance(numeric_level, int):
        numeric_level = logging.INFO

    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    formatter = logging.Formatter(LOG_FORMAT, DATE_FORMAT)

    # stdout: всё, что ниже ERROR (чтобы ERROR не дублировался в stderr)
    stdout_handler: logging.Handler = _DynamicStdoutHandler()
    stdout_handler.setLevel(numeric_level)
    stdout_handler.setFormatter(formatter)
    stdout_handler.addFilter(_MaxLevelFilter(logging.ERROR))
    logger.addHandler(stdout_handler)

    # stderr: только ERROR+, чтобы удобно ловить падения в docker logs 2>&1
    stderr_handler = logging.StreamHandler(stream=sys.stderr)
    stderr_handler.setLevel(logging.ERROR)
    stderr_handler.setFormatter(formatter)
    logger.addHandler(stderr_handler)

    if log_file and log_file.strip():
        file_level = logging.DEBUG if _truthy(os.getenv("LOG_DEBUG_FILE")) else numeric_level
        file_handler = _build_file_handler(log_file.strip())
        file_handler.setLevel(file_level)
        logger.addHandler(file_handler)
        _extra_handlers.append(file_handler)

    # Приглушаем болтливые сторонние логгеры
    logging.getLogger("aiohttp").setLevel(max(numeric_level, logging.WARNING))
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("curl_cffi").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)

    _configured = True
    logger.debug("logging.configured level=%s file=%s", level, log_file)
    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Возвращает дочерний логгер приложения ``avito_bot.<name>``."""

    if not name:
        return logging.getLogger(ROOT_LOGGER_NAME)
    if name.startswith(ROOT_LOGGER_NAME):
        return logging.getLogger(name)
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{name}")
