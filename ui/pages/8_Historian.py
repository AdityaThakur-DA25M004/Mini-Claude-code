# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Historian — passive timeline of coding activity."""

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

from ui.state import page_setup

ctx = page_setup()
historian = ctx.historian
session_id = ctx.session_id

st.title("🕰️ Historian")
st.subheader("Development Historian")
st.caption("Passive observer of coding activity — records events, never edits code.")

hist_tabs = st.tabs(["Timeline", "Summary", "Why Changed", "Resume", "Progress"])

with hist_tabs[0]:
    tl_limit = st.slider("Max events", 10, 100, 30, key="tl_limit")
    tl = historian.timeline(session_id=session_id, limit=tl_limit)
    if tl:
        st.dataframe(
            [
                {
                    "time": time.strftime("%H:%M:%S", time.localtime(e["timestamp"])),
                    "event": e["event_type"],
                    "tool": e["tool_name"],
                    "details": json.dumps(e["metadata"], default=str)[:120],
                }
                for e in tl
            ],
            use_container_width=True,
        )
    else:
        st.info("No events recorded yet for this session.")

with hist_tabs[1]:
    st.text(historian.get_summary(session_id=session_id))

with hist_tabs[2]:
    file_query = st.text_input("File path", placeholder="auth.py", key="why_file")
    if file_query:
        st.text(historian.why_changed(file_query, session_id=session_id))

with hist_tabs[3]:
    resume_data = historian.resume(session_id)
    st.metric("Total events", resume_data["total_events"])
    if resume_data["modified_files"]:
        st.write("**Modified files:**", ", ".join(resume_data["modified_files"]))
    if resume_data["open_issues"]:
        st.write("**Open issues:**")
        for issue in resume_data["open_issues"]:
            st.write(f"- {issue}")
    st.text(resume_data["summary"])

with hist_tabs[4]:
    progress = historian.feature_progress(session_id)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Files modified", len(progress["files_modified"]))
    c2.metric("Tests passed", progress["tests_passed"])
    c3.metric("Tests failed", progress["tests_failed"])
    c4.metric("Errors", progress["errors"])
    mc1, mc2 = st.columns(2)
    mc1.metric("Searches", progress["searches"])
    mc2.metric("Reviews", progress["reviews"])
