"""Tests for the staged Verification Pipeline.

Offline and deterministic (no API key, no network). Covers stage status/confidence
derivation, the seven-stage run, the aggregate decision, the planner replanning
hook, and the graph-node integration (flag-off no-op + flag-on gating).
"""

from __future__ import annotations

import json

import pytest

from agent.reasoning import planner
from agent.repository.manager import (
    get_repository_manager,
    reset_repository_manager,
)
from agent.review_agent.context import RepoContext
from agent.review_agent.graph_node import review_node, review_router
from agent.review_agent.models import Finding, ReviewDecision, Severity
from agent.verification import stages as stage_mod
from agent.verification.models import (
    PipelineReport,
    StageResult,
    StageStatus,
    confidence_from_findings,
    status_from_findings,
)
from agent.verification.pipeline import VerificationPipeline
from config import settings


def _ai(tool, args, call_id):
    return {"role": "assistant", "tool_calls": [{"name": tool, "args": args, "id": call_id}]}


def _tool_result(call_id, content):
    return {"role": "tool", "tool_call_id": call_id, "content": content}


def _crit():
    return Finding(severity=Severity.Critical.value, category="correctness", explanation="x", confidence=1.0)


def _major():
    return Finding(severity=Severity.Major.value, category="regression", explanation="x", confidence=0.6)


def _minor():
    return Finding(severity=Severity.Minor.value, category="style", explanation="x", confidence=0.7)


# ── models: status / confidence derivation ────────────────────────────────────

def test_status_from_findings():
    assert status_from_findings([]) is StageStatus.Passed
    assert status_from_findings([_minor()]) is StageStatus.Warning
    assert status_from_findings([_major()]) is StageStatus.Warning
    assert status_from_findings([_crit()]) is StageStatus.Failed
    assert status_from_findings([], ran=False) is StageStatus.Skipped


def test_confidence_decreases_with_severity():
    assert confidence_from_findings([]) == 1.0
    assert confidence_from_findings([_minor()]) > confidence_from_findings([_major()])
    assert confidence_from_findings([_crit()]) == pytest.approx(0.0)


def test_stage_result_build_and_skipped():
    r = StageResult.build("s", [_minor()], summary={"k": 1})
    assert r.status == StageStatus.Warning.value
    assert 0.0 < r.confidence < 1.0
    assert r.to_dict()["findings"][0]["severity"] == "minor"

    sk = StageResult.skipped("s2", "no snapshot")
    assert sk.status == StageStatus.Skipped.value
    assert sk.confidence == 1.0


def test_pipeline_report_finalize_aggregates():
    report = PipelineReport(stages=[
        StageResult.build("a", [_minor()]),
        StageResult.build("b", [_major()]),
        StageResult.skipped("c", "n/a"),
    ])
    report.finalize()
    assert report.decision == ReviewDecision.Iterate.value  # major present, no critical
    assert report.overall_status == StageStatus.Warning.value
    assert report.counts()["major"] == 1
    assert report.confidence_delta < 0.0


def test_pipeline_report_critical_returns_to_editing():
    report = PipelineReport(stages=[StageResult.build("a", [_crit()])]).finalize()
    assert report.decision == ReviewDecision.ReturnToEditing.value
    assert report.overall_status == StageStatus.Failed.value


# ── full pipeline run ─────────────────────────────────────────────────────────

def test_pipeline_no_edits_accepts():
    report = VerificationPipeline().run({"messages": []})
    assert report.decision == ReviewDecision.Accept.value
    assert report.reviewed_edits == []
    assert report.stages == []


def test_pipeline_runs_seven_stages_on_clean_edit():
    reset_repository_manager()
    msgs = [_ai("edit_file", {"file_path": "clean.py", "content": '"""ok."""\n\nVALUE = 1\n'}, "1")]
    report = VerificationPipeline().run({"messages": msgs})
    names = [s.name for s in report.stages]
    assert names == [
        "static_analysis", "repository_consistency", "dependency_validation",
        "test_discovery", "test_execution", "regression_prediction", "review_agent",
    ]
    # every stage exposes status/confidence/findings
    for s in report.stages:
        d = s.to_dict()
        assert set(d) >= {"name", "status", "confidence", "findings"}
    assert report.decision == ReviewDecision.Accept.value


def test_pipeline_syntax_error_fails_static_stage():
    reset_repository_manager()
    msgs = [_ai("edit_file", {"file_path": "b.py", "content": "def f(:\n"}, "1")]
    report = VerificationPipeline().run({"messages": msgs})
    static = next(s for s in report.stages if s.name == "static_analysis")
    assert static.status == StageStatus.Failed.value
    assert report.decision == ReviewDecision.ReturnToEditing.value
    assert report.overall_status == StageStatus.Failed.value


def test_pipeline_rollback_fails_test_execution():
    reset_repository_manager()
    msgs = [
        _ai("write_and_test", {"workspace_root": "/w", "file_path": "m.py", "content": "y = 2\n"}, "2"),
        _tool_result("2", json.dumps({"passed": False, "rolled_back": True})),
    ]
    report = VerificationPipeline().run({"messages": msgs})
    texec = next(s for s in report.stages if s.name == "test_execution")
    assert texec.status == StageStatus.Failed.value
    assert report.decision == ReviewDecision.ReturnToEditing.value


# ── repo-aware stages ─────────────────────────────────────────────────────────

@pytest.fixture()
def repo_ctx(tmp_path):
    (tmp_path / "auth.py").write_text(
        '"""Auth."""\n\n\ndef login(u, p):\n    return True\n', encoding="utf-8"
    )
    (tmp_path / "app.py").write_text(
        '"""App."""\nfrom auth import login\n\n\ndef run(u, p):\n    return login(u, p)\n',
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_auth.py").write_text(
        "from auth import login\n\n\ndef test_login():\n    assert login(1, 2)\n", encoding="utf-8"
    )
    reset_repository_manager()
    mgr = get_repository_manager()
    snap = mgr.parse_repository(tmp_path)
    from agent.repository.impact import ImpactAnalyzer
    ctx = RepoContext(
        snapshot=snap,
        symbol_index=mgr.get_symbol_index(snap),
        call_graph=mgr.get_call_graph(snap),
        import_graph=mgr.get_import_graph(snap),
        dependency_graph=mgr.get_dependency_graph(snap),
        impact=ImpactAnalyzer(),
    )
    yield ctx
    reset_repository_manager()


def test_test_discovery_finds_impacted_tests(repo_ctx):
    from agent.review_agent.models import EditRecord
    edit = EditRecord(file_path="auth.py", content="def login(u, p):\n    return False\n")
    result = stage_mod.test_discovery([edit], repo_ctx, {})
    assert result.status != StageStatus.Skipped.value
    # test_auth depends on auth → discovered as impacted
    assert any("test" in t for t in result.summary.get("impacted_tests", []))


def test_repo_stages_skipped_without_snapshot():
    from agent.review_agent.models import EditRecord
    edit = EditRecord(file_path="x.py", content="def f():\n    return 1\n")
    for fn in (stage_mod.repository_consistency, stage_mod.dependency_validation,
               stage_mod.test_discovery, stage_mod.regression_prediction):
        assert fn([edit], None, {}).status == StageStatus.Skipped.value


# ── planner replanning hook ───────────────────────────────────────────────────

def test_record_verification_accept_is_noop():
    tg = {"tasks": [{"id": "t1", "objective": "solve", "status": "Running", "kind": "solve",
                     "attempts": 0, "confidence": 0.5}], "status": "in_progress"}
    out = planner.record_verification(tg, {"decision": "accept", "stages": []})
    assert out == tg


def test_record_verification_failure_bumps_attempts_and_adds_task():
    tg = {"tasks": [{"id": "t1", "objective": "solve", "status": "Running", "kind": "solve",
                     "attempts": 0, "confidence": 0.5}], "status": "in_progress"}
    report = {"decision": "return_to_editing",
              "stages": [{"name": "static_analysis", "status": "failed"}]}
    out = planner.record_verification(tg, report)
    running = next(t for t in out["tasks"] if t["id"] == "t1")
    assert running["attempts"] == 1
    assert any("fix verification failures" in t["objective"] for t in out["tasks"])


def test_record_verification_no_graph():
    assert planner.record_verification(None, {"decision": "return_to_editing"}) == {}


# ── graph-node integration ────────────────────────────────────────────────────

def test_node_noop_when_pipeline_disabled(monkeypatch):
    monkeypatch.setattr(settings, "enable_review_agent", False, raising=False)
    monkeypatch.setattr(settings, "enable_verification_pipeline", False, raising=False)
    msgs = [_ai("edit_file", {"file_path": "b.py", "content": "def f(:\n"}, "1")]
    assert review_node({"messages": msgs}) == {}
    assert review_router({}) == "finalize"


def test_node_runs_pipeline_when_enabled(monkeypatch):
    monkeypatch.setattr(settings, "enable_review_agent", False, raising=False)
    monkeypatch.setattr(settings, "enable_verification_pipeline", True, raising=False)
    monkeypatch.setattr(settings, "max_review_rounds", 2, raising=False)
    reset_repository_manager()
    msgs = [_ai("edit_file", {"file_path": "b.py", "content": "def f(:\n"}, "1")]
    updates = review_node({"messages": msgs, "confidence": {"overall": 0.9}})
    assert updates["review_decision"] == ReviewDecision.ReturnToEditing.value
    assert "verification_report" in updates
    assert updates["verification_report"]["overall_status"] == StageStatus.Failed.value
    assert isinstance(updates["verification_stages"], list) and updates["verification_stages"]
    assert review_router(updates) == "reedit"


def test_node_pipeline_updates_task_graph_on_failure(monkeypatch):
    monkeypatch.setattr(settings, "enable_verification_pipeline", True, raising=False)
    reset_repository_manager()
    tg = {"tasks": [{"id": "t1", "objective": "solve", "status": "Running", "kind": "solve",
                     "attempts": 0, "confidence": 0.5}], "status": "in_progress"}
    msgs = [_ai("edit_file", {"file_path": "b.py", "content": "def f(:\n"}, "1")]
    updates = review_node({"messages": msgs, "task_graph": tg})
    assert "task_graph" in updates
    assert any("fix verification failures" in t["objective"] for t in updates["task_graph"]["tasks"])
