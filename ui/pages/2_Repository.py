# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Repository — index and manage repositories."""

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

from ui.services import retrieval_service
from ui.state import page_setup

page_setup()

st.title("📂 Repository")
st.caption(
    "Index multiple repositories. Chat can search across all of them or a selected subset."
)

repo_url = st.text_input("GitHub repository URL", placeholder="https://github.com/owner/repo")
repo_url = (repo_url or "").strip()

col_idx, col_q = st.columns([1, 2])
with col_idx:
    if st.button("Add to index", type="primary") and repo_url:
        with st.spinner("Cloning and indexing…"):
            try:
                store = retrieval_service.add_repo(repo_url)
                st.success(
                    f"Indexed {retrieval_service.label_for(repo_url)} — "
                    f"store now holds {store.size()} chunks"
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Failed: {exc}")
with col_q:
    query = st.text_input("Search indexed context (all repos)")
    if query:
        for chunk in retrieval_service.search(query):
            label = getattr(chunk, "repo", "?")
            with st.expander(f"[{label}] {chunk.file_path}  {chunk.start_line}–{chunk.end_line}"):
                st.code(chunk.text, language=chunk.language)

st.divider()
st.subheader("Indexed repositories")
repos = retrieval_service.manifest().get("repos", {})
if not repos:
    st.info("No repositories indexed yet. Add one above.")
else:
    total_chunks = sum(r.get("chunks", 0) for r in repos.values())
    st.caption(f"{len(repos)} repos · {total_chunks} total chunks")
    for label, meta in sorted(repos.items()):
        c1, c2, c3 = st.columns([3, 1, 1])
        c1.markdown(f"**{label}**  \n`{meta.get('url', '')}`")
        c2.metric("chunks", meta.get("chunks", 0))
        if c3.button("🗑 Remove", key=f"rm_{label}"):
            with st.spinner(f"Removing {label}…"):
                retrieval_service.remove_repo(label)
                st.rerun()
