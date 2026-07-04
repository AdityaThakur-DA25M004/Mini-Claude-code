# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Mini Claude Code — Streamlit entrypoint (Home).

This is the thin entrypoint for the multipage app. Feature surfaces live in
``ui/pages/`` and are auto-discovered by Streamlit; shared logic lives in
``ui/services/`` and ``ui/components/``. Pages import only from those layers,
never directly from ``agent`` / ``evaluation`` / ``review``.
"""

from __future__ import annotations

# Ensure the project root is importable before any `ui.*` / `agent.*` import,
# so `streamlit run ui/app.py` works even without an editable install.
import sys
from pathlib import Path

for _cand in Path(__file__).resolve().parents:
    if (_cand / "config.py").exists():
        if str(_cand) not in sys.path:
            sys.path.insert(0, str(_cand))
        break

import streamlit as st

from ui.state import page_setup

ctx = page_setup()

st.title("Mini Claude Code")
st.caption(
    "A coding-agent workbench. Index GitHub repos, chat with them, review code, "
    "run evals, edit files under test, review PRs — and drive the Architecture "
    "V2.1 subsystems (Run Manager, Planner Stack, Context Manager, and more)."
)

st.subheader("Where to go")
col1, col2 = st.columns(2)
with col1:
    st.markdown(
        "**Core**\n"
        "- 💬 **Chat** — ask questions about indexed repositories\n"
        "- 📂 **Repository** — index and manage repositories\n"
        "- 🔍 **Review** — AI code review + generated tests\n"
        "- 📝 **Files** — edit code safely under test\n"
        "- 🤖 **PR Bot** — review a GitHub pull request"
    )
with col2:
    st.markdown(
        "**Pipeline & observability**\n"
        "- 🧩 **Pipeline** — toggle the 6 V2.1 subsystems per session\n"
        "- 🗂️ **Run Manager** — durable run lifecycle dashboard\n"
        "- 🧪 **Agent Evals** — agent-task suite + pass-rate scores\n"
        "- 📊 **Evals** — HumanEval pass@1 benchmark\n"
        "- 📈 **Runs** — cost/latency history\n"
        "- 🕰️ **Historian** — timeline of coding activity"
    )

st.info(
    "Use the sidebar to switch pages and set your **Session ID**. The Session ID "
    "scopes chat memory and the Historian timeline; keep it stable across pages "
    "to see a coherent session.",
    icon="💡",
)

st.caption(f"Session: `{ctx.session_id}`  ·  Start on **Repository** to index a repo, then **Chat**.")
