"""Универсальный асинхронный retry с экспоненциальным backoff и jitter.

Поддерживает:
* собственный коллбэк ``should_retry`` (например, «только на 403/429/сеть»);
* коллбэк ``retry_after`` — если исключение само сообщает, сколько ждать
  (например, aiogram ``TelegramRetryAfter``), задержка берётся из него;
* ``on_retry`` — хук для логирования/счётчиков;
* остановку по ``asyncio.CancelledError`` (всегда пробрасывается наружу).
"""

from __future__ import annotations

import asyncio
import functools
import random
from collections.abc import Awaitable, Callable
from typing import Any, Final, TypeVar

from app.utils.logging import get_logger

T = TypeVar("T")

log = get_logger(__name__)

DEFAULT_RETRYABLE_EXCEPTIONS: Final[tuple[type[BaseException], ...]] = (
    asyncio.TimeoutError,
    ConnectionError,
    OSError,
)


def compute_backoff(
    attempt: int,
    base_delay: float,
    max_delay: float,
    factor: float = 2.0,
    jitter: float = 0.35,
) -> float:
    """Считает задержку перед следующей попыткой.

    :param attempt: номер уже завершившейся попытки, начиная с 1.
    :param base_delay: базовая задержка в секундах.
    :param max_delay: верхняя граница задержки.
    :param factor: множитель экспоненты.
    :param jitter: доля случайного разброса (0.35 = +-35 %).
    """

    raw = base_delay * (factor ** max(0, attempt - 1))
    capped = min(raw, max_delay)
    if jitter <= 0:
        return capped
    spread = capped * jitter
    return max(0.0, capped + random.uniform(-spread, spread))


async def async_retry(
    func: Callable[..., Awaitable[T]],
    *args: Any,
    retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    factor: float = 2.0,
    jitter: float = 0.35,
    retryable_exceptions: tuple[type[BaseException], ...] = DEFAULT_RETRYABLE_EXCEPTIONS,
    should_retry: Callable[[BaseException], bool] | None = None,
    retry_after: Callable[[BaseException], float | None] | None = None,
    on_retry: Callable[[int, BaseException, float], None] | None = None,
    operation: str | None = None,
    **kwargs: Any,
) -> T:
    """Вызывает ``func(*args, **kwargs)`` с повторами при ошибках.

    :param retries: количество повторов ПОСЛЕ первой неудачной попытки.
    :raises BaseException: последнее исключение, если все попытки провалились.
    """

    if retries < 0:
        raise ValueError("retries must be >= 0")

    name = operation or getattr(func, "__qualname__", repr(func))
    total_attempts = retries + 1

    for attempt in range(1, total_attempts + 1):
        try:
            return await func(*args, **kwargs)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - фильтрация ниже
            is_last = attempt >= total_attempts
            retryable = isinstance(exc, retryable_exceptions)
            if should_retry is not None:
                retryable = bool(should_retry(exc))
                if not retryable:
                    retryable = isinstance(exc, retryable_exceptions)
            if is_last or not retryable:
                log.warning(
                    "retry.giveup op=%s attempt=%s/%s error=%s: %s",
                    name,
                    attempt,
                    total_attempts,
                    type(exc).__name__,
                    exc,
                )
                raise

            delay = compute_backoff(attempt, base_delay, max_delay, factor, jitter)
            if retry_after is not None:
                hinted = retry_after(exc)
                if hinted is not None:
                    delay = min(max(float(hinted), 0.5), max(max_delay, float(hinted)))
            log.info(
                "retry.schedule op=%s attempt=%s/%s delay=%.2fs error=%s: %s",
                name,
                attempt,
                total_attempts,
                delay,
                type(exc).__name__,
                exc,
            )
            if on_retry is not None:
                on_retry(attempt, exc, delay)
            await asyncio.sleep(delay)

    raise RuntimeError(f"unreachable: retry loop finished without result for {name}")


def with_retry(
    retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    operation: str | None = None,
) -> Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]:
    """Декоратор-обёртка над :func:`async_retry` для простых случаев."""

    def decorator(func: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> T:
            return await async_retry(
                func,
                *args,
                retries=retries,
                base_delay=base_delay,
                max_delay=max_delay,
                operation=operation or func.__qualname__,
                **kwargs,
            )

        return wrapper

    return decorator
