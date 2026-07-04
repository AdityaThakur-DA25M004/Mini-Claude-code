# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Evals — HumanEval pass@1 benchmark report."""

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

st.title("📊 Evals")
st.subheader("HumanEval report")

col_run, col_n = st.columns([1, 1])
with col_n:
    n_problems = st.slider("Problems", 5, 20, 5)
with col_run:
    if st.button("Run eval", type="primary"):
        with st.spinner(f"Running {n_problems} HumanEval problems…"):
            try:
                eval_service.run_humaneval(n_problems)
                st.success("Eval complete")
            except Exception as exc:
                st.error(f"Eval failed: {exc}")

if eval_service.HUMANEVAL_MD.exists():
    st.markdown(eval_service.HUMANEVAL_MD.read_text(encoding="utf-8"))
if eval_service.HUMANEVAL_CHART.exists() and eval_service.HUMANEVAL_CHART.stat().st_size > 0:
    st.image(str(eval_service.HUMANEVAL_CHART))
if not eval_service.HUMANEVAL_MD.exists():
    st.info("No report yet. Run an eval above or `make eval`.")
