# ruff: noqa: E402 — imports intentionally follow the sys.path bootstrap below.
"""Runs — dashboard of everything you've done (cost/latency history)."""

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

from ui.state import page_setup

ctx = page_setup()
history = ctx.history

st.title("📈 Runs")
st.subheader("Run history")

stats = history.stats()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total runs", stats["total_runs"])
c2.metric("Total cost", f"${stats['total_cost_usd']:.4f}")
c3.metric("Avg latency", f"{stats['avg_latency_s']:.1f}s")
c4.metric(
    "Pass rate",
    f"{stats['pass_rate']:.0%}" if stats["pass_rate"] is not None else "—",
)

if stats["by_kind"]:
    st.caption("Runs by type")
    st.bar_chart(stats["by_kind"])

kind_filter = st.selectbox("Filter", ["all", "chat", "review", "eval", "patch", "pr_review"])
runs = history.list_runs(None if kind_filter == "all" else kind_filter, limit=100)
if runs:
    st.dataframe(
        [
            {
                "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(r.created_at)),
                "kind": r.kind,
                "model": r.model,
                "prompt": r.prompt[:60],
                "cost": f"${r.cost_usd:.4f}",
                "latency": f"{r.latency_s:.1f}s",
                "test": "✅" if r.test_passed else "❌" if r.test_passed is False else "—",
            }
            for r in runs
        ],
        use_container_width=True,
    )
else:
    st.info("No runs recorded yet.")
