"""Integration tests: Review Agent wired into the LangGraph loop.

Verifies the graph gains a ``review`` node on the completion edge, that the
flag-off path is a transparent no-op end to end, and that re-edit guidance is
correctly gated.
"""

from __future__ import annotations

import pytest

from agent import nodes
from config import settings


def test_graph_has_review_node():
    from agent.graph import graph

    inner = getattr(graph, "get_graph", None)
    if inner is None:  # SimpleGraph fallback (langgraph not installed)
        pytest.skip("compiled graph unavailable")
    nodes_ = set(graph.get_graph().nodes)
    assert "review" in nodes_
    assert {"model", "tools", "observe", "reflect", "finalize"} <= nodes_


def test_flag_off_completion_path_finalizes(monkeypatch):
    # No API key → call_model returns a plain assistant message (no tool calls),
    # so the run goes model → review (no-op) → finalize without error.
    monkeypatch.setattr(settings, "enable_review_agent", False, raising=False)
    monkeypatch.setattr(settings, "anthropic_api_key", "", raising=False)
    from agent.graph import graph

    out = graph.invoke({"messages": [{"role": "user", "content": "hello"}]})
    assert out.get("finished") is True
    assert out.get("stop_reason")
    # Review Agent left no trace when disabled.
    assert "review_decision" not in out


def test_review_guidance_present_only_when_reediting(monkeypatch):
    monkeypatch.setattr(settings, "enable_review_agent", True, raising=False)
    state = {
        "review_decision": "return_to_editing",
        "review_findings": [
            {"severity": "critical", "explanation": "does not parse",
             "affected_files": ["b.py"], "suggested_fix": "fix syntax"},
            {"severity": "minor", "explanation": "style", "affected_files": ["b.py"]},
        ],
    }
    text = nodes._review_guidance(state)
    assert "CRITICAL" in text and "b.py" in text
    assert "minor" not in text.lower()  # only critical/major surfaced

    # Accepted review → no steering.
    assert nodes._review_guidance({"review_decision": "accept", "review_findings": []}) == ""


def test_review_guidance_off_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "enable_review_agent", False, raising=False)
    state = {"review_decision": "return_to_editing",
             "review_findings": [{"severity": "critical", "explanation": "x", "affected_files": []}]}
    assert nodes._review_guidance(state) == ""
