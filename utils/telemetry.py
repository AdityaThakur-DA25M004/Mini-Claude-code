"""Lightweight span-based performance telemetry.

Wraps any callable with a structured log event recording duration,
token counts, and arbitrary metadata. No extra dependencies required —
everything goes through structlog.

Usage
-----
    from utils.telemetry import span

    @span("call_model")
    def call_model(state):
        ...

    # Or as a context manager for fine-grained sections:
    with span.start("sandbox_exec", code_len=len(code)) as s:
        result = execute(code)
        s.set(exit_code=result.exit_code, duration_s=result.duration_s)
"""

from __future__ import annotations

import functools
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any, TypeVar

from utils.logger import get_logger

logger = get_logger(__name__)
F = TypeVar("F", bound=Callable[..., Any])


class _SpanContext:
    """Mutable bag of metadata for a running span."""

    def __init__(self, name: str, **initial: Any) -> None:
        self.name = name
        self._data: dict[str, Any] = dict(initial)
        self._start = time.perf_counter()

    def set(self, **kwargs: Any) -> None:
        """Attach additional key-value metadata to the span."""
        self._data.update(kwargs)

    def finish(self, **kwargs: Any) -> None:
        duration_ms = round((time.perf_counter() - self._start) * 1000, 1)
        logger.info(
            f"span.{self.name}",
            duration_ms=duration_ms,
            **self._data,
            **kwargs,
        )


class span:
    """Decorator and context-manager for lightweight performance spans.

    As a decorator::

        @span("generate_code")
        def generate_code(task, language):
            ...

    As a context manager::

        with span.start("embed_chunks", n=len(chunks)) as s:
            vecs = embedder.encode(texts)
            s.set(dim=vecs.shape[1])
    """

    def __init__(self, name: str, **meta: Any) -> None:
        self.name = name
        self.meta = meta

    def __call__(self, fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            ctx = _SpanContext(self.name, fn=fn.__name__, **self.meta)
            try:
                result = fn(*args, **kwargs)
                ctx.finish(status="ok")
                return result
            except Exception as exc:
                ctx.finish(status="error", error=type(exc).__name__)
                raise

        return wrapper  # type: ignore[return-value]

    @staticmethod
    @contextmanager
    def start(name: str, **initial: Any) -> Generator[_SpanContext, None, None]:
        """Context-manager form for sections inside a function."""
        ctx = _SpanContext(name, **initial)
        try:
            yield ctx
            ctx.finish(status="ok")
        except Exception as exc:
            ctx.finish(status="error", error=type(exc).__name__)
            raise
