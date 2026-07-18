"""Tests for agent wiring, node behaviour, and tools."""

from __future__ import annotations

from unittest.mock import MagicMock

from agent.graph import graph
from agent.nodes import call_model, should_continue
from agent.tools import TOOLS

# ── Graph integration ─────────────────────────────────────────────────────────

def test_graph_invoke_returns_messages(sample_state, mock_chat_anthropic):
    state = graph.invoke(sample_state)
    assert "messages" in state
    assert len(state["messages"]) >= 1


def test_graph_invoke_without_api_key(sample_state, monkeypatch):
    monkeypatch.setattr("config.settings.anthropic_api_key", "")
    state = graph.invoke(sample_state)
    assert "messages" in state
    assert state["messages"]


# ── Node: should_continue ─────────────────────────────────────────────────────

def test_should_continue_ends_at_max_corrections(sample_state):
    sample_state["correction_count"] = 999
    assert should_continue(sample_state) == "end"


def test_should_continue_routes_to_tools(sample_state):
    msg = MagicMock()
    msg.tool_calls = [{"name": "generate_code", "args": {"task": "x"}}]
    sample_state["messages"].append(msg)
    sample_state["correction_count"] = 0
    assert should_continue(sample_state) == "tools"


def test_should_continue_ends_with_no_tool_calls(sample_state):
    msg = MagicMock()
    msg.tool_calls = []
    sample_state["messages"].append(msg)
    assert should_continue(sample_state) == "end"


def test_should_continue_retries_on_model_error(sample_state):
    # A failed model call (no tool calls, but flagged) must be retried, not
    # finalized as a clean "model_finished" completion.
    msg = MagicMock()
    msg.tool_calls = []
    sample_state["messages"].append(msg)
    sample_state["correction_count"] = 1  # under the cap
    sample_state["model_call_error"] = True
    assert should_continue(sample_state) == "retry"


def test_should_continue_stops_when_model_errors_exhaust_corrections(sample_state):
    # Once retries hit the correction cap the run stops (the cap check wins), so
    # stop_reason() reports max_corrections rather than model_finished.
    msg = MagicMock()
    msg.tool_calls = []
    sample_state["messages"].append(msg)
    sample_state["correction_count"] = 999
    sample_state["model_call_error"] = True
    assert should_continue(sample_state) == "end"


def test_call_model_flags_error_on_failure(sample_state, monkeypatch):
    # When the model client raises, call_model must set model_call_error so the
    # router retries instead of mistaking the failure for a final answer.
    import agent.nodes as nodes

    class _Boom:
        def __init__(self, *a, **k):
            pass

        def bind_tools(self, *a, **k):
            return self

        def invoke(self, *a, **k):
            raise RuntimeError("Failed to generate a valid tool call.")

    monkeypatch.setattr("langchain_anthropic.ChatAnthropic", _Boom)
    monkeypatch.setattr("config.settings.anthropic_api_key", "test-key")
    out = nodes.call_model(sample_state)
    assert out.get("model_call_error") is True
    assert out.get("correction_count", 0) >= 1


# ── Node: call_model ──────────────────────────────────────────────────────────

def test_call_model_returns_updated_messages(sample_state, mock_chat_anthropic):
    result = call_model(sample_state)
    assert "messages" in result
    assert len(result["messages"]) > len(sample_state["messages"])


def test_call_model_no_api_key_returns_stub(sample_state, monkeypatch):
    monkeypatch.setattr("config.settings.anthropic_api_key", "")
    result = call_model(sample_state)
    assert "messages" in result
    last = result["messages"][-1]
    content = last.get("content") if isinstance(last, dict) else getattr(last, "content", "")
    assert isinstance(content, str) and len(content) > 0


# ── Tools ─────────────────────────────────────────────────────────────────────

def test_tools_list_has_expected_count():
    assert len(TOOLS) >= 4


def test_all_tools_have_name_and_docstring():
    for t in TOOLS:
        assert getattr(t, "name", None) or getattr(t, "__name__", None)
        assert getattr(t, "description", None) or getattr(t, "__doc__", None)


def test_generate_code_no_api_key_returns_stub(monkeypatch):
    monkeypatch.setattr("config.settings.anthropic_api_key", "")
    tool = next(t for t in TOOLS if getattr(t, "name", None) == "generate_code")
    result = tool.invoke({"task": "add two numbers", "language": "python"})
    assert "def solution" in result or "NotImplementedError" in result or "stub" in result.lower()


def test_read_file_missing_path():
    tool = next(t for t in TOOLS if getattr(t, "name", None) == "read_file")
    result = tool.invoke({"path": "/nonexistent/does_not_exist.py"})
    assert "not found" in result.lower() or "error" in result.lower()


def test_scaffold_package_tool():
    tool = next(t for t in TOOLS if getattr(t, "name", None) == "scaffold_package")
    result = tool.invoke({"spec": "a calculator", "package_name": "calc"})
    assert "calc/core.py" in result
    assert "FILE:" in result


def test_retrieve_context_no_store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import agent.capabilities as cap_mod
    monkeypatch.setattr(cap_mod, "_vector_store", None)
    monkeypatch.setattr(cap_mod, "_get_store", lambda: None)
    tool = next(t for t in TOOLS if getattr(t, "name", None) == "retrieve_context")
    result = tool.invoke({"query": "add function"})
    assert "no repository index" in result.lower() or "index" in result.lower()
