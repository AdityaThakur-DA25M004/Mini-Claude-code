"""Tests for the reasoning loop subsystem (agent/reasoning).

Every component is deterministic and offline; these tests need no API key. The
final section exercises the flag-gated integration into the LangGraph loop and
asserts backward compatibility when the reasoning loop is disabled.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from agent.reasoning import (
    confidence,
    effectiveness,
    evidence,
    observation,
    planner,
    retrieval,
    stagnation,
)
from agent.reasoning import reflection as reflection_mod
from agent.reasoning.models import COMPLETED, PENDING


def _obs(tool: str, content: str, ok: bool = True) -> dict:
    return {"tool": tool, "content": content, "ok": ok, "chars": len(content)}


# ── Goal 1: intelligent observation ───────────────────────────────────────────

def test_observation_extracts_learned_and_focus():
    a = observation.analyze([_obs("read_file", "def login(): pass\nclass Auth: pass")])
    assert a["learned"]
    assert "login" in a["focus"]["functions"]
    assert "Auth" in a["focus"]["classes"]
    assert a["confidence_delta"] > 0
    assert a["plan_still_valid"] is True


def test_observation_flags_errors_and_invalidation():
    a = observation.analyze([_obs("run_tests", "Error: boom", ok=False)])
    assert a["confidence_delta"] < 0
    assert a["invalidated_assumptions"]
    assert a["needs_more_evidence"] is True


def test_observation_detects_empty_results():
    a = observation.analyze([_obs("retrieve_context", "No matches found")])
    assert a["needs_more_evidence"] is True
    assert a["confidence_delta"] < 0


def test_observation_strengthens_known_focus():
    prior = {"files": [], "functions": ["login"], "classes": []}
    a = observation.analyze([_obs("read_file", "def login(): pass")], prior_focus=prior)
    assert a["strengthened_assumptions"]


# ── Goal 3: confidence + evidence ─────────────────────────────────────────────

def test_confidence_accumulates_and_tracks_trend():
    conf, ev = confidence.update(None, None, {"confidence_delta": 0.3, "learned": ["x"]}, now=1.0)
    assert conf["overall"] == pytest.approx(0.3)
    conf, ev = confidence.update(conf, ev, {"confidence_delta": 0.3, "learned": ["y"]}, now=2.0)
    assert conf["overall"] == pytest.approx(0.6)
    assert confidence.trend_direction(conf) == "rising"
    assert "x" in ev["collected"] and "y" in ev["collected"]


def test_confidence_clamped_and_missing_tracked():
    conf, ev = confidence.update(
        None, None,
        {"confidence_delta": -0.5, "needs_more_evidence": True, "invalidated_assumptions": ["gap"]},
        now=1.0,
    )
    assert conf["overall"] == 0.0  # clamped at floor
    assert "gap" in ev["missing"]


def test_is_confident_threshold():
    assert confidence.is_confident({"overall": 0.8}, 0.75) is True
    assert confidence.is_confident({"overall": 0.5}, 0.75) is False


# ── Goal 2: planner task graph ────────────────────────────────────────────────

def test_planner_seeds_and_advances():
    tg = planner.ingest(None, {"focus": {"files": ["calc.py"]}, "learned": ["found"]},
                        goal="fix calc", explored=set(), confidence_overall=0.1)
    objectives = [t["objective"] for t in tg["tasks"]]
    assert any("calc.py" in o for o in objectives)
    assert tg["next_objective"]


def test_planner_completes_explored_task():
    tg = planner.ingest(None, {"focus": {"files": ["calc.py"]}, "learned": ["x"]},
                        goal="g", explored={"file:calc.py"}, confidence_overall=0.9)
    inspect = next(t for t in tg["tasks"] if "calc.py" in t["objective"])
    assert inspect["status"] == COMPLETED


def test_planner_merges_duplicates():
    tasks = [
        {"id": "a", "objective": "inspect x", "status": PENDING, "confidence": 0.0},
        {"id": "b", "objective": "inspect x", "status": COMPLETED, "confidence": 1.0},
    ]
    merged = planner.merge_duplicates(tasks)
    assert len(merged) == 1 and merged[0]["status"] == COMPLETED


def test_planner_splits_task():
    tg = planner.init_graph("root")
    root_id = tg["tasks"][0]["id"]
    tg2 = planner.split_task(tg, root_id, ["sub a", "sub b"])
    assert len(tg2["tasks"]) == 3
    subs = [t for t in tg2["tasks"] if t["depends_on"] == [root_id]]
    assert len(subs) == 2


def test_planner_all_complete():
    tg = {"tasks": [{"id": "a", "objective": "x", "status": COMPLETED}]}
    assert planner.all_complete(tg) is True
    assert planner.all_complete({"tasks": []}) is False


# ── Goal 4: tool effectiveness ────────────────────────────────────────────────

def test_effectiveness_distinguishes_useful_from_successful():
    # ok but no learning => successful, not useful.
    eff = effectiveness.record(None, [_obs("grep", "ok")], {"learned": []})
    assert eff["grep"]["invocations"] == 1
    assert eff["grep"]["useful"] == 0
    # ok and learning => useful.
    eff = effectiveness.record(eff, [_obs("grep", "hit")], {"learned": ["found"]})
    assert eff["grep"]["useful"] == 1


def test_effectiveness_low_value_and_ranking():
    eff = None
    for _ in range(3):
        eff = effectiveness.record(eff, [_obs("noop", "ok")], {"learned": []})
    assert effectiveness.is_low_value(eff, "noop") is True
    eff = effectiveness.record(eff, [_obs("good", "x")], {"learned": ["y"]})
    assert effectiveness.rank_tools(eff)[0] == "good"
    assert "noop" in effectiveness.low_value_tools(eff)


def test_effectiveness_consecutive_failures():
    eff = None
    for _ in range(3):
        eff = effectiveness.record(eff, [_obs("t", "Error", ok=False)], {"learned": []})
    assert eff["t"]["consecutive_failures"] == 3
    assert effectiveness.is_low_value(eff, "t") is True


# ── Goal 5: semantic stagnation ───────────────────────────────────────────────

def test_semantic_stagnation_collapses_synonyms():
    keys: list[str] = []
    for q in ("login", "auth", "authentication"):
        keys = stagnation.push(keys, [{"name": "grep", "args": {"q": q}}], produced_evidence=False)
    assert stagnation.is_semantically_stuck(keys, 3) is True


def test_semantic_stagnation_not_stuck_when_productive():
    keys: list[str] = []
    for q, prod in (("login", False), ("auth", True), ("authentication", False)):
        keys = stagnation.push(keys, [{"name": "grep", "args": {"q": q}}], produced_evidence=prod)
    assert stagnation.is_semantically_stuck(keys, 3) is False


def test_semantic_stagnation_distinct_strategies():
    keys: list[str] = []
    for q in ("auth", "database", "rendering"):
        keys = stagnation.push(keys, [{"name": "grep", "args": {"q": q}}], produced_evidence=False)
    assert stagnation.is_semantically_stuck(keys, 3) is False


# ── Goal 6: evidence graph ────────────────────────────────────────────────────

def test_evidence_graph_tracks_exploration():
    g = evidence.update(None, {"focus": {"files": ["a.py"], "functions": ["f"], "classes": []},
                              "learned": ["x"]}, iteration=1)
    assert "file:a.py" in g["explored"]
    assert ["file:a.py", "defines", "symbol:f"] in g["edges"]


def test_evidence_graph_detects_redundant_read():
    g = evidence.update(None, {"focus": {"files": ["a.py"]}, "learned": ["x"]}, iteration=1)
    redundant = evidence.is_redundant(g, {"focus": {"files": ["a.py"]}, "learned": []})
    assert redundant is True


# ── Goal 7: dynamic retrieval hints ───────────────────────────────────────────

def test_retrieval_hints_target_missing_kind():
    a = {"needs_more_evidence": True, "focus": {"files": ["m.py"], "functions": [], "classes": []}}
    ev = {"missing": ["need the failing test coverage"]}
    hints = retrieval.derive_hints(a, ev)
    assert any(h["need"] == "tests" for h in hints)
    assert retrieval.render_hint_text(hints)


def test_retrieval_no_hints_when_evidence_sufficient():
    assert retrieval.derive_hints({"needs_more_evidence": False}, {"missing": []}) == []


# ── Goal 8/9: reflection + adaptive termination ───────────────────────────────

def test_reflect_on_flags_stuck_and_replan():
    state = {
        "reasoning": {"learned": [], "plan_still_valid": False, "needs_more_evidence": True, "redundant": True},
        "confidence": {"overall": 0.2, "trend": [0.5, 0.3, 0.2]},
        "tool_effectiveness": {},
        "task_graph": {"tasks": []},
    }
    r = reflection_mod.reflect_on(state)
    assert r["should_replan"] is True
    assert r["stuck"] is True
    assert r["effective"] is False


def test_should_stop_adaptively_on_confident_complete(monkeypatch):
    monkeypatch.setattr("config.settings.reasoning_confidence_threshold", 0.75)
    state = {
        "task_graph": {"tasks": [{"id": "a", "objective": "x", "status": COMPLETED}]},
        "confidence": {"overall": 0.9},
        "observations": [_obs("review_code", "no issues found")],
    }
    assert reflection_mod.should_stop_adaptively(state) == "confident_complete"


def test_should_not_stop_when_low_confidence():
    state = {
        "task_graph": {"tasks": [{"id": "a", "objective": "x", "status": COMPLETED}]},
        "confidence": {"overall": 0.2},
        "observations": [_obs("review_code", "no issues found")],
    }
    assert reflection_mod.should_stop_adaptively(state) is None


# ── Reflect node gating (Goal 8 + backward compatibility) ─────────────────────

def test_reflect_node_noop_when_disabled(monkeypatch):
    monkeypatch.setattr("config.settings.enable_reasoning_loop", False)
    assert reflection_mod.reflect({"iterations": 1}) == {}


def test_reflect_node_produces_trace_when_enabled(monkeypatch):
    monkeypatch.setattr("config.settings.enable_reasoning_loop", True)
    state = {
        "iterations": 1,
        "session_id": "s1",
        "reasoning": {"learned": ["x"], "redundant": False, "needs_more_evidence": False},
        "confidence": {"overall": 0.5, "trend": [0.3, 0.5]},
        "evidence": {"collected": ["x"], "missing": []},
        "tool_effectiveness": {},
        "task_graph": {"tasks": []},
    }
    out = reflection_mod.reflect(state)
    assert "reflection" in out
    assert len(out["reasoning_trace"]) == 1


# ── Loop integration + backward compatibility ─────────────────────────────────

def _ai(calls):
    m = MagicMock()
    m.type = "ai"
    m.tool_calls = calls
    m.content = ""
    return m


def test_observe_flag_off_returns_base_keys_only(monkeypatch):
    monkeypatch.setattr("config.settings.enable_reasoning_loop", False)
    from agent.loop import observe

    msgs = [
        {"role": "user", "content": "goal"},
        _ai([{"name": "read_file", "args": {"path": "a"}}]),
        {"role": "tool", "name": "read_file", "content": "def f(): pass"},
    ]
    out = observe({"messages": msgs})
    assert "reasoning" not in out and "confidence" not in out
    assert set(out) >= {"iterations", "observations", "plan", "action_signatures"}


def test_observe_flag_on_enriches(monkeypatch):
    monkeypatch.setattr("config.settings.enable_reasoning_loop", True)
    from agent.loop import observe

    msgs = [
        {"role": "user", "content": "fix calc"},
        _ai([{"name": "read_file", "args": {"path": "calc.py"}}]),
        {"role": "tool", "name": "read_file", "content": "def add(a, b): return a + b"},
    ]
    out = observe({"messages": msgs})
    assert "reasoning" in out and "confidence" in out and "task_graph" in out
    assert out["confidence"]["overall"] > 0


def test_should_iterate_semantic_stop(monkeypatch):
    monkeypatch.setattr("config.settings.enable_reasoning_loop", True)
    monkeypatch.setattr("config.settings.max_semantic_repeats", 3)
    from agent.loop import STOP_SEMANTIC_STAGNATION, should_iterate, stop_reason

    keys: list[str] = []
    for q in ("login", "auth", "authentication"):
        keys = stagnation.push(keys, [{"name": "grep", "args": {"q": q}}], produced_evidence=False)
    state = {"semantic_keys": keys}
    assert should_iterate(state) == "end"
    assert stop_reason(state) == STOP_SEMANTIC_STAGNATION


def test_graph_has_reflect_node():
    from agent.graph import graph

    g = getattr(graph, "get_graph", lambda: None)()
    if g is None or not hasattr(g, "nodes"):
        pytest.skip("langgraph not installed")
    assert "reflect" in g.nodes
