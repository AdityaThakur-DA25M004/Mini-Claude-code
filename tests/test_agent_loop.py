"""Tests for the iterative reasoning loop (Observe -> Think -> Act -> Observe).

These exercise the new ``agent.loop`` primitives and the rewired graph without
needing an API key — everything here runs offline.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from agent import loop
from agent.loop import (
    STOP_CONFIDENT,
    STOP_MAX_ITERATIONS,
    STOP_MAX_TOOL_ROUNDS,
    STOP_STAGNATION,
    action_signature,
    finalize,
    observe,
    should_iterate,
    stop_reason,
)


def _tool_message(name: str, content: str) -> dict:
    return {"role": "tool", "name": name, "content": content}


def _ai_with_tool_calls(calls: list[dict]) -> MagicMock:
    msg = MagicMock()
    msg.type = "ai"
    msg.tool_calls = calls
    msg.content = ""
    return msg


# ── observe: folds tool outputs into observations + revises the plan ──────────

def test_observe_increments_iteration_and_seeds_goal():
    state = {
        "messages": [
            {"role": "user", "content": "Fix the bug in calc.py"},
            _ai_with_tool_calls([{"name": "read_file", "args": {"path": "calc.py"}}]),
            _tool_message("read_file", "def add(a, b): return a - b"),
        ],
    }
    out = observe(state)
    assert out["iterations"] == 1
    assert out["plan"]["goal"].startswith("Fix the bug")
    assert out["plan"]["steps"][0]["actions"] == ["read_file"]
    assert len(out["observations"]) == 1
    assert out["observations"][0]["tool"] == "read_file"
    assert out["observations"][0]["ok"] is True


def test_observe_marks_error_observations():
    state = {
        "messages": [
            {"role": "user", "content": "do it"},
            _ai_with_tool_calls([{"name": "run_tests", "args": {}}]),
            _tool_message("run_tests", "Error: tests failed"),
        ],
    }
    out = observe(state)
    assert out["observations"][0]["ok"] is False
    assert out["plan"]["steps"][0]["any_error"] is True


def test_observe_is_incremental_across_cycles():
    """A second observe pass only folds in the newly appended tool messages."""
    base_msgs = [
        {"role": "user", "content": "goal"},
        _ai_with_tool_calls([{"name": "read_file", "args": {"path": "a"}}]),
        _tool_message("read_file", "contents-a"),
    ]
    first = observe({"messages": base_msgs})
    # Simulate another Think->Act round appending a new tool result.
    more = [
        *base_msgs,
        _ai_with_tool_calls([{"name": "read_file", "args": {"path": "b"}}]),
        _tool_message("read_file", "contents-b"),
    ]
    second = observe({"messages": more, **first})
    assert second["iterations"] == 2
    # Only one *new* observation folded in this pass (no double-counting).
    assert len(second["observations"]) == 2
    assert len(second["plan"]["steps"]) == 2


# ── stopping conditions ───────────────────────────────────────────────────────

def test_should_iterate_continues_by_default():
    assert should_iterate({"iterations": 1, "tool_rounds": 1}) == "continue"


def test_should_iterate_stops_at_max_iterations(monkeypatch):
    monkeypatch.setattr("config.settings.max_iterations", 3)
    assert should_iterate({"iterations": 3}) == "end"
    assert stop_reason({"iterations": 3}) == STOP_MAX_ITERATIONS


def test_should_iterate_stops_at_max_tool_rounds(monkeypatch):
    monkeypatch.setattr("config.settings.max_tool_rounds", 5)
    assert should_iterate({"tool_rounds": 5}) == "end"
    assert stop_reason({"tool_rounds": 5}) == STOP_MAX_TOOL_ROUNDS


def test_should_iterate_stops_on_stagnation(monkeypatch):
    monkeypatch.setattr("config.settings.max_repeated_actions", 3)
    sig = action_signature([{"name": "read_file", "args": {"path": "x"}}])
    state = {"action_signatures": [sig, sig, sig]}
    assert should_iterate(state) == "end"
    assert stop_reason(state) == STOP_STAGNATION


def test_stagnation_needs_identical_repeats(monkeypatch):
    monkeypatch.setattr("config.settings.max_repeated_actions", 3)
    a = action_signature([{"name": "read_file", "args": {"path": "x"}}])
    b = action_signature([{"name": "read_file", "args": {"path": "y"}}])
    # Different args -> different signatures -> not stagnating.
    assert should_iterate({"action_signatures": [a, b, a]}) == "continue"


def test_action_signature_order_independent():
    c1 = {"name": "read_file", "args": {"path": "a"}}
    c2 = {"name": "run_tests", "args": {}}
    assert action_signature([c1, c2]) == action_signature([c2, c1])


# ── finalize records the stop reason ──────────────────────────────────────────

def test_finalize_confident_when_no_limit_hit():
    out = finalize({"iterations": 1, "tool_rounds": 1})
    assert out["finished"] is True
    assert out["stop_reason"] == STOP_CONFIDENT


def test_finalize_reports_limit_reason(monkeypatch):
    monkeypatch.setattr("config.settings.max_iterations", 2)
    out = finalize({"iterations": 2})
    assert out["stop_reason"] == STOP_MAX_ITERATIONS


# ── graph wiring: the loop nodes are present and reachable ────────────────────

def test_graph_has_loop_nodes():
    from agent.graph import graph

    # The compiled graph should expose the reused + new nodes. When langgraph is
    # unavailable the fallback SimpleGraph is used, so guard on the attribute.
    nodes = getattr(getattr(graph, "get_graph", lambda: None)(), "nodes", None)
    if nodes is None:
        pytest.skip("langgraph not installed; SimpleGraph fallback in use")
    for name in ("model", "tools", "observe", "finalize"):
        assert name in nodes


def test_loop_terminates_on_confident_answer(sample_state, mock_chat_anthropic):
    """A model reply with no tool calls must end the loop (terminate when confident)."""
    from agent.graph import graph

    state = graph.invoke(sample_state)
    assert "messages" in state
    # mock returns tool_calls=[] so the loop should not spin.
    if "stop_reason" in state:
        assert state["stop_reason"] == STOP_CONFIDENT


def test_loop_limits_reads_config():
    limits = loop.loop_limits()
    assert set(limits) == {
        "max_iterations",
        "max_tool_rounds",
        "max_corrections",
        "max_repeated_actions",
    }
    assert all(isinstance(v, int) for v in limits.values())
