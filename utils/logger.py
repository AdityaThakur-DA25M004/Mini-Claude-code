"""Structured logging setup."""

from __future__ import annotations

import os
from typing import Any

from config import settings

try:
    import structlog
except Exception:
    structlog = None  # type: ignore[assignment]


_CONFIGURED = False


class SimpleLogger:
    """Tiny fallback logger used before structlog is installed."""

    def __init__(self, name: str) -> None:
        self.name = name

    def _log(self, level: str, event: str, **fields: Any) -> None:
        suffix = " ".join(f"{k}={v}" for k, v in fields.items())
        print(f"{level.lower()} {self.name} {event} {suffix}".strip())

    def info(self, event: str, **fields: Any) -> None:
        self._log("INFO", event, **fields)

    def warning(self, event: str, **fields: Any) -> None:
        self._log("WARNING", event, **fields)

    def error(self, event: str, **fields: Any) -> None:
        self._log("ERROR", event, **fields)

    def debug(self, event: str, **fields: Any) -> None:
        if settings.log_level.upper() == "DEBUG":
            self._log("DEBUG", event, **fields)


def configure_logging() -> None:
    """Configure structlog once for the process."""

    global _CONFIGURED
    if _CONFIGURED:
        return
    if structlog is None:
        _CONFIGURED = True
        return

    log_level = settings.log_level.upper()
    os.environ.setdefault("LOG_LEVEL", log_level)

    processors: list[Any] = [
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if os.getenv("ENV", "dev").lower() in {"prod", "production"}:
        processors.append(structlog.processors.JSONRenderer())
    else:
        processors.append(structlog.dev.ConsoleRenderer(colors=True))

    structlog.configure(
        processors=processors,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    _CONFIGURED = True


def get_logger(name: str) -> Any:
    """Return a configured logger bound to ``name``."""

    configure_logging()
    if structlog is None:
        return SimpleLogger(name)
    return structlog.get_logger(name)
