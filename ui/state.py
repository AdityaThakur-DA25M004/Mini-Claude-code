"""Shared per-page bootstrap: page config, sidebar, and session context.

Streamlit runs each page in ``ui/pages/`` as its own script, so the sidebar and
session wiring cannot live in a single entrypoint. Every page (and the Home
entrypoint) calls :func:`page_setup` first; it configures the page, renders the
shared sidebar, initializes ``st.session_state`` defaults, and returns a
:class:`PageContext` with the objects pages need.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import streamlit as st

# Importing bootstrap guarantees the project root is on sys.path before any
# `agent.*` / `ui.*` imports below resolve.
from ui import bootstrap  # noqa: F401
from ui.bootstrap import STORE_PATH
from ui.services import flags_service


@dataclass
class PageContext:
    """Everything a page needs from the shared bootstrap."""

    session_id: str
    historian: Any
    history: Any


def _init_session_state() -> None:
    if "turn_count" not in st.session_state:
        st.session_state.turn_count = 0
    if "total_latency" not in st.session_state:
        st.session_state.total_latency = 0.0


def _render_sidebar(history: Any) -> str:
    from config import settings

    with st.sidebar:
        st.subheader("⚡ Session")
        session_id = st.text_input("Session ID", value="default", key="session_id")

        st.metric("Turns", st.session_state.turn_count)
        avg = st.session_state.total_latency / max(1, st.session_state.turn_count)
        st.metric("Avg latency", f"{avg:.1f}s")

        st.caption(f"Model: `{settings.anthropic_model}`")
        st.caption(f"Prompt: `{settings.prompt_version}`")

        if STORE_PATH.exists():
            st.caption(f"📂 Index: `{STORE_PATH.name}` ✓")
        else:
            st.caption("📂 Index: none — use Repository page")

        # Active V2.1 subsystem badges + session-override indicator.
        active = flags_service.active_flag_labels()
        if active:
            st.caption("🧩 Active: " + ", ".join(active))
        if flags_service.has_override():
            st.caption("⚙️ Session flag override active (not .env)")

        try:
            total_cost = history.stats().get("total_cost_usd", 0.0)
            st.caption(f"💰 Recorded cost: ${total_cost:.4f}")
        except Exception:
            pass

    return session_id


def page_setup() -> PageContext:
    """Configure the page, render the sidebar, and return the shared context."""
    st.set_page_config(page_title="Mini Claude Code", layout="wide")

    from agent.historian.context import set_session_id
    from agent.historian.instance import get_historian
    from agent.run_history import RunHistory

    _init_session_state()
    history = RunHistory()
    session_id = _render_sidebar(history)

    set_session_id(session_id)
    historian = get_historian()

    return PageContext(session_id=session_id, historian=historian, history=history)
