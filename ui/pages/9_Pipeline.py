# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Pipeline — control and observe the six Architecture V2.1 subsystems.

The flags here are **per-session overrides**: toggling them never writes ``.env``
or mutates the global ``settings`` singleton. The Chat page and the probe box
below read the active snapshot per turn, so with everything at its .env default
behavior is byte-identical to the base agent.
"""

from __future__ import annotations

# Ensure the project root is importable before any `ui.*` import, so this page
# runs even when Streamlit executes it without an editable install.
import sys
from pathlib import Path

for _cand in Path(__file__).resolve().parents:
    if (_cand / "config.py").exists():
        if str(_cand) not in sys.path:
            sys.path.insert(0, str(_cand))
        break

import json
import time

import streamlit as st

from agent.memory import MemoryStore
from ui.services import flags_service
from ui.services.agent_service import run_chat_turn
from ui.services.flags_service import FLAG_META, SESSION_LIVE_FLAGS, FlagSnapshot
from ui.state import page_setup

ctx = page_setup()
session_id = ctx.session_id

st.title("🧩 Pipeline")
st.caption(
    "Toggle the V2.1 subsystems for this session and watch them light up. "
    "Off by default — the base agent is untouched until you flip a flag."
)

defaults = flags_service.default_flags()
current = flags_service.current_flags()

st.subheader("Subsystem flags")
values: dict[str, bool] = {}
for name, (label, env) in FLAG_META.items():
    wkey = f"flag_{name}"
    st.session_state.setdefault(wkey, getattr(current, name))

    disabled = False
    suffix = ""
    if name == "enable_planner_stack" and not values.get("enable_run_manager", False):
        disabled = True
        suffix = " — requires Run Manager"

    scope_note = "" if name in SESSION_LIVE_FLAGS else "  ·  applies to indexing/graph (global)"
    checked = st.checkbox(
        f"{label}{suffix}",
        key=wkey,
        disabled=disabled,
        help=f"Default from .env `{env}`: {getattr(defaults, name)}{scope_note}",
    )
    values[name] = False if disabled else bool(checked)

snapshot = FlagSnapshot(**values)
flags_service.set_flags(snapshot)

# Override vs .env default indicator.
if snapshot != defaults:
    st.warning("⚙️ Session override active — differs from the .env defaults.", icon="⚙️")
    if st.button("Reset to .env defaults"):
        for name in FLAG_META:
            st.session_state[f"flag_{name}"] = getattr(defaults, name)
        flags_service.clear_override()
        st.rerun()
else:
    st.success("Matching .env defaults (no session override).", icon="✅")

with st.expander("Session snapshot vs. .env defaults"):
    st.dataframe(
        [
            {
                "subsystem": FLAG_META[name][0],
                "env var": FLAG_META[name][1],
                ".env default": getattr(defaults, name),
                "session": getattr(snapshot, name),
                "live on chat": "yes" if name in SESSION_LIVE_FLAGS else "indexing/graph",
            }
            for name in FLAG_META
        ],
        use_container_width=True,
    )

st.divider()

# ── Probe turn + live observability ──────────────────────────────────────────
st.subheader("Run a probe turn")
st.caption(
    "Runs one real chat turn with the flags above (under a `::probe` session) so "
    "each enabled stage emits events. This calls the model and costs budget."
)
probe_session = f"{session_id}::probe"
probe_prompt = st.text_input("Probe prompt", placeholder="e.g. Add a docstring to utils/cost.py")

if st.button("Run probe turn", type="primary") and probe_prompt:
    saved_messages = st.session_state.get("messages")
    st.session_state.messages = []
    placeholder = st.empty()
    try:
        with st.spinner("Running probe turn…"):
            run_chat_turn(
                probe_prompt,
                use_rag=False,
                session_id=probe_session,
                history=ctx.history,
                memory=MemoryStore(),
                target_placeholder=placeholder,
                flags=snapshot,
            )
    except Exception as exc:
        st.error(f"Probe failed: {exc}")
    finally:
        st.session_state.messages = saved_messages if saved_messages is not None else []

st.subheader("Pipeline events (probe session)")
timeline = ctx.historian.timeline(session_id=probe_session, limit=50)
if timeline:
    st.dataframe(
        [
            {
                "time": time.strftime("%H:%M:%S", time.localtime(e["timestamp"])),
                "event": e["event_type"],
                "tool": e["tool_name"],
                "details": json.dumps(e["metadata"], default=str)[:160],
            }
            for e in timeline
        ],
        use_container_width=True,
    )
else:
    st.info("No pipeline events yet. Enable one or more flags, then run a probe turn.")
