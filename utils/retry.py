"""Retry helpers for external APIs."""

from __future__ import annotations

from collections.abc import Callable
from typing import ParamSpec, TypeVar

try:
    from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter
except Exception:
    retry = None  # type: ignore[assignment]
    retry_if_exception_type = None  # type: ignore[assignment,misc]
    stop_after_attempt = None  # type: ignore[assignment,misc]
    wait_exponential_jitter = None  # type: ignore[assignment,misc]

from config import settings
from utils.logger import get_logger

P = ParamSpec("P")
R = TypeVar("R")

logger = get_logger(__name__)


def _retryable_errors() -> tuple[type[BaseException], ...]:
    errors: list[type[BaseException]] = [TimeoutError, ConnectionError]
    try:
        import requests

        errors.append(requests.RequestException)
    except Exception:
        pass
    try:
        import anthropic

        errors.extend([anthropic.RateLimitError, anthropic.APIStatusError, anthropic.APIConnectionError])
    except Exception:
        pass
    return tuple(errors)


def retry_api() -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Retry API-like calls with jittered exponential backoff."""

    if retry is None:
        return lambda fn: fn

    return retry(
        retry=retry_if_exception_type(_retryable_errors()),
        stop=stop_after_attempt(settings.retry_max_attempts),
        wait=wait_exponential_jitter(
            initial=settings.retry_base_delay,
            max=60,
        ),
        before_sleep=lambda state: logger.warning(
            "retrying",
            attempt=state.attempt_number,
            fn=getattr(state.fn, "__name__", "unknown"),
            error=str(state.outcome.exception()) if state.outcome else None,
        ),
        reraise=True,
    )
