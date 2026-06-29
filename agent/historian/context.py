"""Session context for event emission.

Tools need a session_id to tag events, but their signatures don't carry one.
This module provides a contextvars-based session ID so the graph (or UI) can
set it once per turn and all capability functions pick it up automatically.
"""

from __future__ import annotations

import contextvars

_session_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "historian_session_id", default="default"
)


def get_session_id() -> str:
    return _session_id.get()


def set_session_id(session_id: str) -> contextvars.Token[str]:
    return _session_id.set(session_id)
