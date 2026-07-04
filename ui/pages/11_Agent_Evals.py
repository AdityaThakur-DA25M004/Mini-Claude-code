# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Agent Evals — the agent-task suite (evaluation/), distinct from HumanEval.

Runs real tasks through the production pipeline and scores five stages
(planning / repository / context / tool / verification). Live runs cost money and
are gated behind an explicit confirm + budget cap; browsing persisted results is
offline-safe.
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

import streamlit as st

from ui.services import eval_service
from ui.state import page_setup

page_setup()

st.title("🧪 Agent Evals")
st.caption(
    "Agent-task suite: bug fixes, refactors, renames, test generation, docs, and "
    "reviews executed through the real pipeline. Separate from the HumanEval page."
)

# ── Task browser ─────────────────────────────────────────────────────────────
try:
    grouped = eval_service.tasks_by_category()
except Exception as exc:
    st.error(f"Could not load tasks: {exc}")
    grouped = {}

st.subheader("Task browser")
selected_ids: list[str] = []
if not grouped:
    st.info("No agent tasks found under `evaluation/tasks/`.")
else:
    for category, tasks in grouped.items():
        with st.expander(f"{category} ({len(tasks)})"):
            for task in tasks:
                if st.checkbox(
                    f"`{task.id}` — {getattr(task, 'difficulty', '?')}",
                    key=f"task_{task.id}",
                    help=getattr(task, "description", "")[:200],
                ):
                    selected_ids.append(task.id)

# ── Run controls (budget-gated, explicit confirm) ────────────────────────────
st.subheader("Run selected tasks")
r1, r2 = st.columns(2)
with r1:
    budget = st.number_input("Budget cap (USD)", min_value=0.5, max_value=20.0, value=4.0, step=0.5)
with r2:
    repeat = st.number_input("Repeat each task", min_value=1, max_value=5, value=1, step=1)

st.caption(f"Selected: {len(selected_ids)} task(s).")
confirm = st.checkbox("I understand this runs the real model and spends API budget.")
run_clicked = st.button(
    "Run agent tasks",
    type="primary",
    disabled=not (selected_ids and confirm),
)

if run_clicked:
    with st.spinner(f"Running {len(selected_ids)} task(s) (budget ${budget:.2f})…"):
        try:
            outcome = eval_service.run_agent_tasks(
                selected_ids, budget=float(budget), repeat=int(repeat)
            )
            st.success(
                f"Done. Remaining budget: "
                f"${outcome['remaining_budget']:.4f} / ${outcome['max_budget']:.2f}"
            )
        except Exception as exc:
            st.error(f"Run failed: {exc}")

st.divider()

# ── Aggregate results (offline-safe) ─────────────────────────────────────────
st.subheader("Aggregate pass rate")
agg = eval_service.load_aggregate()
if agg is None:
    st.info("No `runs/aggregate.json` yet. Run tasks above to build a baseline.")
else:
    overall = agg.get("overall", {})
    o1, o2, o3 = st.columns(3)
    o1.metric("Pass rate", f"{overall.get('pass_rate', 0.0) * 100:.1f}%")
    o2.metric("Passed", f"{overall.get('passed', 0)}/{overall.get('total', 0)}")
    o3.metric("Avg score", f"{overall.get('avg_score', 0.0)}/10")
    st.dataframe(
        [
            {
                "category": cat,
                "passed": b["passed"],
                "total": b["total"],
                "pass rate": f"{b['pass_rate'] * 100:.1f}%",
                "avg score": f"{b['avg_score']}/10",
            }
            for cat, b in agg.get("by_category", {}).items()
        ],
        use_container_width=True,
    )

# ── PipelineScores breakdown (from runs/summary.json) ────────────────────────
st.subheader("Pipeline stage scores")
summary = eval_service.load_summary()
if summary is None:
    st.info("No `runs/summary.json` yet — run at least one task with V2.1 flags on.")
else:
    st.caption(f"Averaged over {summary.get('v21_runs', 0)} V2.1-active run(s).")
    s1, s2, s3, s4, s5 = st.columns(5)
    s1.metric("Planning", f"{summary.get('planner_score', 0.0)}/10")
    s2.metric("Repository", f"{summary.get('repository_score', 0.0)}/10")
    s3.metric("Context", f"{summary.get('context_score', 0.0)}/10")
    s4.metric("Tool", f"{summary.get('tool_score', 0.0)}/10")
    s5.metric("Verification", f"{summary.get('verification_score', 0.0)}/10")

# ── Browse past runs (offline) ───────────────────────────────────────────────
st.subheader("Browse past runs")
run_dirs = eval_service.list_run_dirs(limit=50)
if not run_dirs:
    st.info("No completed run directories under `runs/`.")
else:
    rows = []
    for d in run_dirs:
        metrics = eval_service.load_run_metrics(d) or {}
        scores = metrics.get("scores", {})
        rows.append(
            {
                "run": d.name,
                "success": metrics.get("success"),
                "overall": scores.get("overall_score"),
                "cost": f"${metrics.get('estimated_cost', 0.0):.4f}",
                "time (ms)": round(metrics.get("total_time_ms", 0.0), 1),
            }
        )
    st.dataframe(rows, use_container_width=True)
