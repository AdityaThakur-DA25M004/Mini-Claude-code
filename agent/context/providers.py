"""Provider protocols and lightweight adapters for the Context Manager.

The ContextManager depends ONLY on these protocols — no FAISS, SQLite, OpenAI,
or LangGraph imports appear here. Real adapters are wired in at the UI/Planner
boundary by passing callables.

Protocols
---------
RetrievalProvider   — semantic search over indexed repos
MemoryProvider      — load conversation memory for a session
ConversationProvider — normalize/filter a raw message list
PromptProvider      — supply the system prompt string

Adapters
--------
CallableRetrievalProvider   — wraps ``(query, k, repos?) -> str``
StaticMemoryProvider        — returns a fixed pre-loaded message list
StaticConversationProvider  — identity: echoes whatever list is passed
StaticPromptProvider        — returns a fixed system-prompt string
NoopRetrievalProvider       — always returns empty string (default/test)
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class RetrievalProvider(Protocol):
    """Perform semantic search and return a formatted text blob."""

    def retrieve(
        self,
        query: str,
        k: int = 5,
        repos: list[str] | None = None,
    ) -> str: ...


@runtime_checkable
class MemoryProvider(Protocol):
    """Load historical conversation messages for a session."""

    def load(
        self,
        session_id: str,
        limit: int = 50,
    ) -> list[dict[str, str]]: ...


@runtime_checkable
class ConversationProvider(Protocol):
    """Return a normalized view of a raw message list."""

    def load(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]: ...


@runtime_checkable
class PromptProvider(Protocol):
    """Supply the system prompt for the current agent configuration."""

    def get_system_prompt(self) -> str: ...


# ── Adapters ──────────────────────────────────────────────────────────────────


class CallableRetrievalProvider:
    """Adapts a plain callable to :class:`RetrievalProvider`.

    The callable signature must be ``(query: str, k: int, repos: list[str] | None) -> str``.
    The repos argument may be omitted if the callable doesn't support it.
    """

    def __init__(self, fn: Callable[..., str]) -> None:
        self._fn = fn

    def retrieve(self, query: str, k: int = 5, repos: list[str] | None = None) -> str:
        try:
            return self._fn(query, k, repos)
        except TypeError:
            return self._fn(query, k)


class StaticMemoryProvider:
    """Returns a pre-loaded message list regardless of session_id."""

    def __init__(self, messages: list[dict[str, str]]) -> None:
        self._messages = list(messages)

    def load(self, session_id: str, limit: int = 50) -> list[dict[str, str]]:
        return self._messages[-limit:]


class StaticConversationProvider:
    """Identity provider — returns the same message list passed to it."""

    def load(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return list(messages)


class StaticPromptProvider:
    """Returns a fixed system-prompt string."""

    def __init__(self, prompt: str) -> None:
        self._prompt = prompt

    def get_system_prompt(self) -> str:
        return self._prompt


class NoopRetrievalProvider:
    """Always returns empty string (used when retrieval is disabled)."""

    def retrieve(self, query: str, k: int = 5, repos: list[str] | None = None) -> str:
        return ""


class NoopMemoryProvider:
    """Always returns an empty message list."""

    def load(self, session_id: str, limit: int = 50) -> list[dict[str, str]]:
        return []
