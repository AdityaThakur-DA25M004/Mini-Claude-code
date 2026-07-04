# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Review — AI code review with optional generated tests."""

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

from config import settings
from ui.services import review_service
from ui.state import page_setup

ctx = page_setup()

st.title("🔍 Review")

code_input = st.text_area("Paste code to review", height=240)
lang = st.selectbox("Language", ["python", "javascript", "typescript", "diff"])
review_ctx = st.text_input("Context (optional)")
run_tdd = st.checkbox("Run TDD loop (generate → sandbox → fix)")

if st.button("Review and generate tests", type="primary") and code_input:
    reviewer, generator = review_service.new_reviewer(), review_service.new_generator()
    t0 = time.perf_counter()
    with st.spinner("Reviewing…"):
        review = reviewer.review(code_input, lang, context=review_ctx)
    left, right = st.columns(2)
    with left:
        st.subheader("Review")
        c1, c2 = st.columns(2)
        c1.metric("Score", f"{review.score}/10")
        c2.metric("Risk", review.risk.upper())
        st.write(review.summary)
        for issue in review.issues:
            icon = {"error": "🔴", "warning": "🟡", "info": "🔵"}.get(issue.severity, "⚪")
            st.markdown(f"{icon} **L{issue.line}** — {issue.message}  \n_{issue.suggestion}_")
        if review.metrics:
            m = review.metrics
            mc1, mc2, mc3 = st.columns(3)
            mc1.metric("LOC", m.loc)
            mc2.metric("Avg cx", m.avg_complexity)
            mc3.metric("Maintainability", f"{m.maintainability_index:.0f}")
    with right:
        st.subheader("Tests")
        tdd_passed = None
        if run_tdd:
            with st.spinner("TDD loop…"):
                tdd = generator.generate_and_run(code_input, language=lang)
            tdd_passed = tdd.passed
            st.caption("✅ Passed" if tdd.passed else f"❌ Failed ({tdd.iterations_taken} iters)")
            st.code(tdd.tests_code, language="python")
            if tdd.final_code != code_input:
                st.subheader("Fixed code")
                st.code(tdd.final_code, language=lang)
        else:
            st.code(generator.generate(code_input, lang), language="python")
    review_cost = getattr(reviewer, "last_cost", 0.0)
    gen_cost = getattr(generator, "total_cost", 0.0)
    ctx.history.record(
        "review", code_input[:200], settings.anthropic_model,
        cost_usd=review_cost + gen_cost,
        latency_s=time.perf_counter() - t0, test_passed=tdd_passed,
        prompt_version=settings.prompt_version,
    )
