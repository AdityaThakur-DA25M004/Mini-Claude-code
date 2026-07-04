# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Help — what each page does."""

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

from ui.state import page_setup

page_setup()

st.title("❓ Help")
st.caption(
    "Mini Claude Code is a coding-agent workbench. Index GitHub repos, then chat "
    "with them, review code, run evals, edit files under test, review PRs — and "
    "drive the Architecture V2.1 subsystems."
)

with st.expander("💬 Chat — ask questions about your indexed repositories", expanded=True):
    st.markdown(
        "- Ask about code, architecture, or specific files across indexed repositories.\n"
        "- **Use indexed repository context**: when on, answers are grounded in the indexed code.\n"
        "- **Repos to search**: scope to one/more repos, or leave empty to search all.\n"
        "- Badges show sourcing: 📘 repo summary, 👤 authorship, 🔎 indexed code chunks."
    )

with st.expander("📂 Repository — index and manage repositories"):
    st.markdown(
        "- Paste a GitHub URL and **Add to index** to clone, chunk, and embed a repo.\n"
        "- Multiple repos accumulate in a shared index; **Remove** drops one.\n"
        "- **Search indexed context** runs a quick semantic search across everything."
    )

with st.expander("🔍 Review / 📝 Files — review or edit code under test"):
    st.markdown(
        "- **Review**: score out of 10, risk, per-line issues, and (Python) static metrics; "
        "**Run TDD loop** generates tests, runs them in a sandbox, and fixes on failure.\n"
        "- **Files**: edit a file, preview the exact diff, and apply. With tests on, a failing "
        "change is **rolled back** automatically. The patcher guard blocks protected files."
    )

with st.expander("🤖 PR Bot — review a GitHub pull request"):
    st.markdown(
        "- Enter `owner/repo` + PR number for per-file scores, overall risk, and a comment preview.\n"
        "- **Post comment to GitHub** ⚠️ posts publicly — leave OFF to preview. Needs `GITHUB_TOKEN`."
    )

st.divider()
st.subheader("Pipeline & observability")

with st.expander("🧩 Pipeline — control the six V2.1 subsystems", expanded=True):
    st.markdown(
        "- Toggle **Run Manager, Context Manager, Planner Stack, Repository Intelligence, "
        "Incremental Indexing, Tool Orchestrator** for your session.\n"
        "- Toggles are **session overrides** — they never write `.env` or the global settings.\n"
        "- **Planner Stack requires Run Manager** (enforced in the UI).\n"
        "- **Run a probe turn** executes one real turn so each enabled stage emits events."
    )

with st.expander("🗂️ Run Manager — durable run lifecycle dashboard"):
    st.markdown(
        "- Lists persisted runs (id, goal, state, cost, tokens) from `.cache/run_manager.db`.\n"
        "- Inspect a run's state, budget, lifecycle breadcrumb, and latest checkpoint.\n"
        "- **Pause / Resume / Cancel** are guarded by the state machine (illegal actions disabled).\n"
        "- Runs survive an app restart — a durable, resumable lifecycle."
    )

with st.expander("🧪 Agent Evals — agent-task suite"):
    st.markdown(
        "- Browse tasks by category and run them through the real pipeline (budget-capped, confirm-gated).\n"
        "- See aggregate pass rate + the 5-stage PipelineScores from `runs/aggregate.json` / `summary.json`.\n"
        "- Browse past run directories offline (no API spend)."
    )

with st.expander("📊 Evals / 📈 Runs / 🕰️ Historian"):
    st.markdown(
        "- **Evals**: HumanEval pass@1 benchmark with a chart.\n"
        "- **Runs**: cost, latency, and history of every chat/review/eval/edit/PR action.\n"
        "- **Historian**: passive timeline of coding activity, summaries, and progress."
    )

st.divider()
st.subheader("Typical workflow")
st.markdown(
    "1. **Repository** → add one or more GitHub repos.\n"
    "2. **Chat** → turn on indexed context, optionally scope repos, and ask away.\n"
    "3. **Pipeline** → flip on V2.1 subsystems and run a probe to watch them work.\n"
    "4. **Run Manager / Agent Evals** → inspect durable runs and measure pipeline quality.\n"
    "5. **Runs** → check cost, latency, and history of everything."
)
