# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""PR Bot — review a GitHub pull request."""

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
from github_integration.pr_bot import PRReviewBot
from ui.state import page_setup

ctx = page_setup()

st.title("🤖 PR Bot")
st.subheader("GitHub PR review bot")

repo_name = st.text_input("Repository", placeholder="owner/repo")
pr_num = st.number_input("PR number", min_value=1, step=1, value=1)
cols = st.columns(3)
suggest = cols[0].checkbox("Suggest patches")
do_post = cols[1].checkbox("Post comment to GitHub")

if st.button("Review PR", type="primary") and repo_name:
    if do_post:
        st.warning("This will post a public comment on the PR.")
    bot = PRReviewBot()
    t0 = time.perf_counter()
    with st.spinner("Fetching and reviewing PR…"):
        try:
            result = bot.run(
                repo_name, int(pr_num), suggest_patches=suggest, post=do_post
            )
            c1, c2, c3 = st.columns(3)
            c1.metric("Files", len(result.files))
            c2.metric("Avg score", f"{result.avg_score}/10")
            c3.metric("Risk", result.overall_risk.upper())
            if result.posted:
                st.success(f"Comment posted: {result.comment_url}")
            st.markdown("### Comment preview")
            st.markdown(result.comment_body)
            ctx.history.record(
                "pr_review", f"{repo_name}#{pr_num}", settings.anthropic_model,
                cost_usd=getattr(result, "cost_usd", 0.0),
                latency_s=time.perf_counter() - t0,
                metadata={"posted": result.posted},
            )
        except Exception as exc:
            st.error(f"PR review failed: {exc}")
