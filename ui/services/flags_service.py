"""Per-session feature-flag override layer for the V2.1 subsystems.

The UI never writes ``.env`` or mutates the global ``settings`` singleton. Instead
it keeps an immutable :class:`FlagSnapshot` in ``st.session_state``; the agent
service reads the *current* snapshot per turn. With no override set, the snapshot
equals the process ``settings`` values, so behavior is byte-identical to today.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

import streamlit as st

from config import settings

_OVERRIDE_KEY = "_flag_overrides"

# The six additive Architecture V2.1 subsystem flags, with human labels and the
# environment variable each maps to (shown in the UI as the ".env default").
FLAG_META: dict[str, tuple[str, str]] = {
    "enable_run_manager": ("Run Manager", "ENABLE_RUN_MANAGER"),
    "enable_context_manager": ("Context Manager", "ENABLE_CONTEXT_MANAGER"),
    "enable_planner_stack": ("Planner Stack", "ENABLE_PLANNER_STACK"),
    "enable_repository_intelligence": ("Repository Intelligence", "ENABLE_REPOSITORY_INTELLIGENCE"),
    "enable_incremental_indexing": ("Incremental Indexing", "ENABLE_INCREMENTAL_INDEXING"),
    "enable_tool_orchestrator": ("Tool Orchestrator", "ENABLE_TOOL_ORCHESTRATOR"),
}

# Flags actually consulted on the live chat/probe path (the rest apply to
# indexing or the graph and read the global settings at that layer).
SESSION_LIVE_FLAGS = frozenset(
    {"enable_run_manager", "enable_context_manager", "enable_planner_stack"}
)


@dataclass(frozen=True)
class FlagSnapshot:
    """Immutable snapshot of the six V2.1 flags."""

    enable_run_manager: bool = False
    enable_context_manager: bool = False
    enable_planner_stack: bool = False
    enable_repository_intelligence: bool = False
    enable_incremental_indexing: bool = False
    enable_tool_orchestrator: bool = False


def default_flags() -> FlagSnapshot:
    """The snapshot implied by the process ``settings`` (the .env defaults)."""
    return FlagSnapshot(**{f.name: bool(getattr(settings, f.name)) for f in fields(FlagSnapshot)})


def current_flags() -> FlagSnapshot:
    """The active snapshot: the session override if set, else the .env default."""
    override = st.session_state.get(_OVERRIDE_KEY)
    return override if isinstance(override, FlagSnapshot) else default_flags()


def set_flags(snapshot: FlagSnapshot) -> None:
    """Store a per-session override snapshot."""
    st.session_state[_OVERRIDE_KEY] = snapshot


def clear_override() -> None:
    """Drop any session override, reverting to the .env defaults."""
    st.session_state.pop(_OVERRIDE_KEY, None)


def has_override() -> bool:
    """True when the active snapshot differs from the .env defaults."""
    return current_flags() != default_flags()


def active_flag_labels() -> list[str]:
    """Human labels for every currently-enabled flag (for sidebar badges)."""
    flags = current_flags()
    return [FLAG_META[name][0] for name in FLAG_META if getattr(flags, name)]
