# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Files — edit code safely under test (patcher guard preserved)."""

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

from agent.workspace.patcher import Workspace
from agent.workspace.test_runner import apply_patch_and_test
from config import settings
from ui.state import page_setup

ctx = page_setup()

st.title("📝 Files")
st.subheader("Project file editor")

ws_root = st.text_input("Workspace root", value="workspace_demo")
ws = Workspace(ws_root)

col_tree, col_edit = st.columns([1, 2])
with col_tree:
    st.caption("Files")
    tree = ws.file_tree()
    selected = st.selectbox("Open file", ["—"] + tree) if tree else None
    new_name = st.text_input("Or new file path", placeholder="src/example.py")

with col_edit:
    target = new_name or (selected if selected and selected != "—" else "")
    if target:
        current = ws.read(target)
        edited = st.text_area("Content", value=current, height=320, key=f"edit_{target}")

        change = ws.propose_write(target, edited)
        added, removed = change.stat()
        st.caption(f"Pending: +{added} −{removed} lines")
        if change.diff():
            with st.expander("Preview diff"):
                st.code(change.diff(), language="diff")

        run_after = st.checkbox("Run tests after writing", value=True)
        if st.button("Apply change", type="primary"):
            proposal = ws.propose_patch({target: edited}, summary=f"Edit {target}")
            t0 = time.perf_counter()
            if run_after:
                result, written, rolled = apply_patch_and_test(ws, proposal)
                if result.passed:
                    st.success(f"{result.summary} — wrote {', '.join(written)}")
                elif rolled:
                    st.error(f"{result.summary} — changes rolled back")
                    st.code(result.stdout[-1500:] or result.stderr[-1500:])
                ctx.history.record(
                    "patch", f"Edit {target}", settings.anthropic_model,
                    latency_s=time.perf_counter() - t0, test_passed=result.passed,
                )
            else:
                ws.apply(proposal)
                ws.clear_backups()
                st.success(f"Wrote {target} (tests skipped)")
                ctx.history.record(
                    "patch", f"Edit {target}", settings.anthropic_model,
                    latency_s=time.perf_counter() - t0,
                )
    else:
        st.info("Select a file or enter a new path to begin editing.")
