"""Cooperative cancellation primitive for runs.

Introduced in Phase 1 so the cancellation *signal* exists from day one. Later,
the Planner, Tools, Sandbox, and Retrieval can all accept a CancellationToken
and bail out cooperatively — far cheaper than retrofitting cancellation
plumbing across every subsystem afterwards.

The token is an in-memory live signal (not persisted): a checkpoint captures
durable state, while a token reflects a still-running process's intent to stop.
"""

from __future__ import annotations

import threading


class RunCancelledError(Exception):
    """Raised by ``raise_if_cancelled`` when a run has been cancelled."""

    def __init__(self, reason: str = "") -> None:
        self.reason = reason
        super().__init__(reason or "run cancelled")


class CancellationToken:
    """A thread-safe, one-shot cancellation flag.

    Producers call :meth:`cancel`; cooperative consumers poll :attr:`cancelled`
    or call :meth:`raise_if_cancelled` at safe checkpoints.
    """

    def __init__(self) -> None:
        self._event = threading.Event()
        self._reason: str = ""

    def cancel(self, reason: str = "") -> None:
        """Signal cancellation. Idempotent; the first reason wins."""
        if not self._event.is_set():
            self._reason = reason
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    @property
    def reason(self) -> str:
        return self._reason

    def raise_if_cancelled(self) -> None:
        """Raise :class:`RunCancelledError` if cancellation has been requested."""
        if self._event.is_set():
            raise RunCancelledError(self._reason)

    def wait(self, timeout: float | None = None) -> bool:
        """Block until cancelled or ``timeout`` elapses; return cancelled state."""
        return self._event.wait(timeout)
