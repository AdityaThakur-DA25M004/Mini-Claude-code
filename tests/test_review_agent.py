"""Tests for the Review Agent (deterministic-first edit evaluation).

Offline and deterministic: no API key, no network. The LLM-escalation path is
covered only for its gating (it is off by default).
"""

from __future__ import annotations

import json

import pytest

from agent.repository.manager import (
    get_repository_manager,
    reset_repository_manager,
)
from agent.review_agent import checks, verification
from agent.review_agent.agent import ReviewAgent
from agent.review_agent.context import RepoContext
from agent.review_agent.edits import extract_edits
from agent.review_agent.graph_node import review_node, review_router
from agent.review_agent.models import EditRecord, ReviewDecision, Severity
from config import settings


def _ai(tool, args, call_id):
    return {"role": "assistant", "tool_calls": [{"name": tool, "args": args, "id": call_id}]}


def _tool_result(call_id, content):
    return {"role": "tool", "tool_call_id": call_id, "content": content}


# ── edit extraction ───────────────────────────────────────────────────────────

def test_extract_edit_file():
    msgs = [_ai("edit_file", {"file_path": "calc.py", "content": "x = 1\n"}, "1")]
    edits = extract_edits(msgs)
    assert len(edits) == 1
    assert edits[0].file_path == "calc.py"
    assert edits[0].content == "x = 1\n"


def test_extract_write_and_test_captures_outcome():
    msgs = [
        _ai("write_and_test", {"workspace_root": "/w", "file_path": "m.py", "content": "y = 2\n"}, "2"),
        _tool_result("2", json.dumps({"passed": False, "rolled_back": True})),
    ]
    edits = extract_edits(msgs)
    assert edits[0].tests_passed is False
    assert edits[0].rolled_back is True


def test_extract_keeps_latest_per_file():
    msgs = [
        _ai("edit_file", {"file_path": "a.py", "content": "v = 1\n"}, "1"),
        _ai("edit_file", {"file_path": "a.py", "content": "v = 2\n"}, "2"),
    ]
    edits = extract_edits(msgs)
    assert len(edits) == 1
    assert edits[0].content == "v = 2\n"


# ── deterministic checks ───────────────────────────────────────────────────────

def test_syntax_error_is_critical():
    edit = EditRecord(file_path="broken.py", content="def f(:\n    pass\n")
    findings = checks.run_all(edit, None)
    assert len(findings) == 1
    assert findings[0].severity == Severity.Critical.value
    assert findings[0].category == "correctness"
    assert findings[0].confidence == 1.0


def test_syntax_error_short_circuits_other_checks():
    edit = EditRecord(file_path="broken.py", content="this is not python !!!")
    findings = checks.run_all(edit, None)
    assert all(f.category == "correctness" for f in findings)


def test_empty_edit_is_unnecessary():
    edit = EditRecord(file_path="x.py", content="   \n")
    findings = checks.check_unnecessary(edit, None)
    assert findings and findings[0].category == "unnecessary"


def test_style_violations_flagged():
    edit = EditRecord(file_path="x.py", content="x = 1   \n\ty = 2\n")
    findings = checks.check_style(edit)
    assert findings and findings[0].category == "style"


# ── repo-aware checks ──────────────────────────────────────────────────────────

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


def test_regression_risk_for_called_symbol(repo_ctx):
    # login is public + imported/called by app → some blast radius.
    edit = EditRecord(file_path="auth.py", content='def login(u, p):\n    return False\n')
    findings = checks.check_regression(edit, repo_ctx)
    # public symbol with a caller yields a regression finding.
    assert any(f.category == "regression" for f in findings)


def test_missing_tests_flagged_for_uncovered_function(repo_ctx):
    edit = EditRecord(file_path="billing.py", content="def charge(amount):\n    return amount\n")
    findings = checks.check_missing_tests(edit, repo_ctx)
    assert any(f.category == "tests" for f in findings)


def test_covered_function_not_flagged(repo_ctx):
    edit = EditRecord(file_path="auth.py", content="def login(u, p):\n    return True\n")
    findings = checks.check_missing_tests(edit, repo_ctx)
    assert not findings  # login is referenced by test_auth.py


def test_architecture_unresolved_import(repo_ctx):
    edit = EditRecord(file_path="auth.py", content="from auth.nope import missing\n\n\ndef x():\n    return 1\n")
    findings = checks.check_architecture(edit, repo_ctx)
    assert any(f.category == "architecture" for f in findings)


# ── verification ───────────────────────────────────────────────────────────────

def test_verify_rollback_is_critical():
    edits = [EditRecord(file_path="m.py", content="x=1", rolled_back=True)]
    findings, summary = verification.verify({}, edits, None)
    assert summary["task_completed"] is False
    assert any(f.severity == Severity.Critical.value for f in findings)


def test_verify_open_planned_tasks():
    state = {"task_graph": {"tasks": [{"objective": "do x", "status": "Running", "kind": "edit"}]}}
    edits = [EditRecord(file_path="m.py", content="x=1")]
    findings, summary = verification.verify(state, edits, None)
    assert summary["planned_tasks_open"] == 1
    assert any(f.category == "verification" and f.severity == Severity.Major.value for f in findings)


# ── agent decision logic ───────────────────────────────────────────────────────

def test_review_no_edits_accepts():
    report = ReviewAgent().review({"messages": []})
    assert report.decision == ReviewDecision.Accept.value
    assert report.reviewed_edits == []


def test_review_syntax_error_returns_to_editing():
    msgs = [_ai("edit_file", {"file_path": "b.py", "content": "def f(:\n"}, "1")]
    report = ReviewAgent().review({"messages": msgs})
    assert report.decision == ReviewDecision.ReturnToEditing.value
    assert report.confidence_delta <= 0.0


def test_review_clean_edit_accepts():
    msgs = [_ai("edit_file", {"file_path": "clean.py", "content": '"""ok."""\n\nVALUE = 1\n'}, "1")]
    report = ReviewAgent().review({"messages": msgs})
    assert report.decision == ReviewDecision.Accept.value


# ── graph node + router ────────────────────────────────────────────────────────

def test_node_noop_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "enable_review_agent", False, raising=False)
    msgs = [_ai("edit_file", {"file_path": "b.py", "content": "def f(:\n"}, "1")]
    assert review_node({"messages": msgs}) == {}
    assert review_router({}) == "finalize"


def test_node_gates_and_router_reedits(monkeypatch):
    monkeypatch.setattr(settings, "enable_review_agent", True, raising=False)
    monkeypatch.setattr(settings, "max_review_rounds", 2, raising=False)
    reset_repository_manager()
    msgs = [_ai("edit_file", {"file_path": "b.py", "content": "def f(:\n"}, "1")]
    updates = review_node({"messages": msgs, "confidence": {"overall": 0.9}})
    assert updates["review_decision"] == ReviewDecision.ReturnToEditing.value
    assert updates["review_rounds"] == 1
    assert review_router(updates) == "reedit"


def test_router_stops_after_max_rounds(monkeypatch):
    monkeypatch.setattr(settings, "enable_review_agent", True, raising=False)
    monkeypatch.setattr(settings, "max_review_rounds", 2, raising=False)
    state = {"review_decision": ReviewDecision.ReturnToEditing.value, "review_rounds": 3}
    assert review_router(state) == "finalize"
