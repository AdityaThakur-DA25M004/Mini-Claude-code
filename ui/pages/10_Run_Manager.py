# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Run Manager — durable run lifecycle dashboard (Architecture V2.1, Phase 1).

Reads persisted runs from the SQLite-backed store, so browsing history needs no
API spend. Lifecycle actions (pause / resume / cancel) are guarded by the state
machine — illegal actions are disabled rather than errored.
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

import time

import streamlit as st

from agent.run_manager import RunState
from ui.services import run_service
from ui.state import page_setup

page_setup()

st.title("🗂️ Run Manager")
st.caption(
    "Durable, resumable runs owned by the Run Manager while LangGraph stays the "
    "execution engine. Runs persist in `.cache/run_manager.db` and survive restarts."
)

try:
    runs = run_service.list_runs(limit=200)
except Exception as exc:
    st.error(f"Could not load runs: {exc}")
    runs = []

if not runs:
    st.info(
        "No runs yet. Enable **Run Manager** on the Pipeline page (or set "
        "`ENABLE_RUN_MANAGER=true`) and run a chat/probe turn to create one."
    )
    st.stop()

# ── Filter + table ───────────────────────────────────────────────────────────
state_options = ["all"] + [s.value for s in RunState]
state_filter = st.selectbox("Filter by state", state_options)
shown = [r for r in runs if state_filter == "all" or r.state.value == state_filter]

st.dataframe(
    [
        {
            "run_id": r.run_id,
            "goal": r.goal[:60],
            "state": r.state.value,
            "created": time.strftime("%Y-%m-%d %H:%M", time.localtime(r.created_at)),
            "updated": time.strftime("%H:%M:%S", time.localtime(r.updated_at)),
            "cost": f"${r.budget.cost_usd:.4f}",
            "tokens": r.budget.token_used,
        }
        for r in shown
    ],
    use_container_width=True,
)

st.divider()

# ── Run detail ───────────────────────────────────────────────────────────────
st.subheader("Run detail")
run_ids = [r.run_id for r in shown] or [r.run_id for r in runs]
selected_id = st.selectbox("Inspect run", run_ids)

try:
    run = run_service.load_run(selected_id)
except Exception as exc:
    st.error(f"Could not load run: {exc}")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("State", run.state.value)
c2.metric("Cost", f"${run.budget.cost_usd:.4f}")
c3.metric("Tokens", run.budget.token_used)
c4.metric("Retries", run.budget.retry_count)

st.write(f"**Goal:** {run.goal or '—'}")
st.caption(
    f"run_id `{run.run_id}` · session `{run.session_id}` · "
    f"correlation `{run.correlation_id}`"
)
if run.paused_from:
    st.caption(f"Paused from: `{run.paused_from.value}`")
if run.failure_reason:
    st.error(f"Failure reason: {run.failure_reason}")

# Lifecycle timeline (state ordering as a visual breadcrumb).
lifecycle = [
    RunState.Pending, RunState.Planning, RunState.Retrieving, RunState.WaitingApproval,
    RunState.Editing, RunState.Testing, RunState.Reviewing, RunState.Verifying,
]
crumbs = []
for stg in lifecycle:
    mark = "✅" if stg == run.state else "•"
    crumbs.append(f"{mark} {stg.value}")
st.caption(" → ".join(crumbs))
terminal = {RunState.Completed, RunState.Failed, RunState.Cancelled, RunState.Paused}
if run.state in terminal:
    st.caption(f"Terminal/paused state: **{run.state.value}**")

# Checkpoint info.
checkpoint = run_service.latest_checkpoint(run.run_id)
if checkpoint is not None:
    st.caption(
        f"🧷 Latest checkpoint `{checkpoint.checkpoint_id}` at state "
        f"`{checkpoint.state.value}` "
        f"({time.strftime('%H:%M:%S', time.localtime(checkpoint.created_at))})"
    )
else:
    st.caption("No checkpoints for this run.")

# ── Lifecycle actions (guarded by the state machine) ─────────────────────────
st.subheader("Actions")
a1, a2, a3 = st.columns(3)
if a1.button("⏸ Pause", disabled=not run_service.can_pause(run)):
    run_service.pause(run.run_id)
    st.rerun()
if a2.button("▶ Resume", disabled=not run_service.can_resume(run)):
    run_service.resume(run.run_id)
    st.rerun()
if a3.button("✖ Cancel", disabled=not run_service.can_cancel(run)):
    run_service.cancel(run.run_id)
    st.rerun()

st.caption(
    "Durability: these runs live in SQLite. Restart the app and this dashboard "
    "still lists them — proof the Run Manager owns a durable lifecycle."
)
