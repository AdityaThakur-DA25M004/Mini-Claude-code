# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Chat — ask questions about your indexed repositories."""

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

from agent.memory import MemoryStore
from ui.components.messages import content as _content
from ui.components.messages import normalize_role as _normalize_role
from ui.services import retrieval_service
from ui.services.agent_service import run_chat_turn
from ui.state import page_setup

ctx = page_setup()
session_id = ctx.session_id

st.title("💬 Chat")

memory = MemoryStore()

if st.session_state.get("_loaded_session") != session_id:
    st.session_state.messages = memory.load_messages(session_id)
    st.session_state._loaded_session = session_id

# Recompute index existence live so the toggle enables as soon as a repo is indexed.
index_exists = retrieval_service.has_index()
indexed_repos = retrieval_service.indexed_repos() if index_exists else []

rag_col, scope_col = st.columns([1, 2])
with rag_col:
    use_rag = st.checkbox(
        "Use indexed repository context",
        value=st.session_state.get("_use_rag", index_exists),
        disabled=not index_exists,
        key="_use_rag",
        help="Search across the repos selected on the right."
        if index_exists else "No index found. Index a repo in the Repository page first.",
    )
with scope_col:
    scope = st.multiselect(
        "Repos to search (leave empty for all)",
        options=indexed_repos,
        default=[],
        disabled=not (index_exists and use_rag),
        help="Pick one or more repos, or leave empty to search everything. "
             "Select two to ask comparison questions.",
    )
active_scope = scope or None  # None means all

history_box = st.container(height=460)
with history_box:
    for msg in st.session_state.messages:
        role = _normalize_role(msg)
        text = _content(msg)
        if not text:
            continue
        with st.chat_message(role):
            rag = msg.get("_rag") if isinstance(msg, dict) else None
            if rag == "summary":
                st.caption("📘 repo summary")
            elif rag == "author":
                st.caption("👤 repo authorship (metadata)")
            elif rag == "chunks":
                st.caption("🔎 indexed code chunks")
            st.markdown(text)

if prompt := st.chat_input("Ask for code, fixes, or explanations"):
    with history_box:
        st.chat_message("user").markdown(prompt)
        with st.chat_message("assistant"):
            stream_placeholder = st.empty()
            run_chat_turn(
                prompt,
                use_rag,
                session_id=session_id,
                history=ctx.history,
                memory=memory,
                target_placeholder=stream_placeholder,
                scope=active_scope,
            )
    st.rerun()
