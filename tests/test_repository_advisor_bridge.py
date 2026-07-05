"""Tests wiring Repository Intelligence 2.0 into the reasoning loop.

Covers the planner's consumption of recommendations, the reasoning-side bridge
(gating + snapshot requirement + population), and the adaptive-termination
signal. Deterministic and offline.
"""

from __future__ import annotations

import pytest

from agent.reasoning import planner, repo_advisor
from agent.reasoning import reflection as reflection_mod
from agent.reasoning.models import TERMINAL_STATUSES
from agent.repository.manager import (
    get_repository_manager,
    reset_repository_manager,
)
from config import settings

AUTH_SOURCE = '''\
"""Auth."""


def login(user, password):
    return check_password(user, password)


def check_password(user, password):
    return True
'''


@pytest.fixture()
def parsed_repo(tmp_path):
    (tmp_path / "auth.py").write_text(AUTH_SOURCE, encoding="utf-8")
    (tmp_path / "app.py").write_text(
        '"""App."""\nfrom auth import login\ndef run(u, p):\n    return login(u, p)\n',
        encoding="utf-8",
    )
    reset_repository_manager()
    get_repository_manager().parse_repository(tmp_path)
    yield tmp_path
    reset_repository_manager()


@pytest.fixture()
def advisor_on(monkeypatch):
    monkeypatch.setattr(settings, "enable_reasoning_loop", True, raising=False)
    monkeypatch.setattr(settings, "enable_repository_advisor", True, raising=False)


# ── planner consumption (Requirement 3) ───────────────────────────────────────

def test_planner_seeds_from_recommendations():
    recs = [
        {"kind": "edit_location", "target": "auth.login", "confidence": 0.9,
         "file_path": "auth.py", "line": 3},
        {"kind": "file", "target": "app.py", "confidence": 0.5, "file_path": "app.py"},
    ]
    tg = planner.ingest(
        None, {"focus": {"files": []}}, goal="fix login",
        explored=set(), confidence_overall=0.0, recommendations=recs,
    )
    objectives = [t["objective"] for t in tg["tasks"]]
    assert any("edit auth.login" in o for o in objectives)
    assert any("inspect app.py" in o for o in objectives)


def test_planner_skips_explored_recommendations():
    recs = [{"kind": "file", "target": "auth.py", "confidence": 0.9, "file_path": "auth.py"}]
    tg = planner.ingest(
        None, {"focus": {"files": []}}, goal="x",
        explored={"file:auth.py"}, confidence_overall=0.0, recommendations=recs,
    )
    assert all("inspect auth.py" not in t["objective"] for t in tg["tasks"])


def test_planner_without_recommendations_is_unchanged():
    # Backward compatibility: default None recommendations → no advisor tasks.
    tg = planner.ingest(
        None, {"focus": {"files": []}}, goal="x",
        explored=set(), confidence_overall=0.0,
    )
    assert all(t["kind"] in ("solve", "read", "edit", "explore") for t in tg["tasks"])
    # Only the seeded root goal exists (no file/edit tasks discovered).
    assert len(tg["tasks"]) == 1


# ── bridge gating (Requirement 8: backward compatibility) ─────────────────────

def test_advise_noop_when_disabled():
    # Flags default off → no-op regardless of state.
    assert repo_advisor.advise({}, goal="anything") == {}


def test_advise_noop_without_snapshot(advisor_on):
    reset_repository_manager()  # no parse → no snapshot
    assert repo_advisor.advise({"task_graph": {"next_objective": "x"}}, goal="x") == {}
    reset_repository_manager()


# ── bridge population ─────────────────────────────────────────────────────────

def test_advise_populates_recommendations(parsed_repo, advisor_on):
    state = {
        "task_graph": {"next_objective": "fix login", "tasks": [
            {"objective": "fix login", "kind": "fix", "status": "Running"}
        ]},
        "evidence_graph": {"nodes": {}, "edges": [], "explored": []},
        "semantic_keys": [],
        "reasoning": {"focus": {"files": []}},
    }
    out = repo_advisor.advise(state, goal="fix login")
    assert "repo_recommendations" in out
    assert out["repo_recommendations"], "expected non-empty recommendations"
    assert "repo_coverage" in out
    assert 0.0 <= out["repo_coverage"]["repository_coverage"] <= 1.0
    # Every recommendation is a JSON-friendly dict.
    r = out["repo_recommendations"][0]
    assert {"kind", "target", "confidence"} <= set(r)


# ── adaptive termination (Requirement 7) ──────────────────────────────────────

def test_understanding_sufficient_reads_state():
    assert reflection_mod.understanding_sufficient({}) is False
    assert reflection_mod.understanding_sufficient(
        {"repo_coverage": {"understanding_sufficient": True}}
    ) is True


def test_adaptive_stop_on_repository_understood(monkeypatch):
    monkeypatch.setattr(settings, "reasoning_confidence_threshold", 0.5, raising=False)
    state = {
        "repo_coverage": {"understanding_sufficient": True},
        "confidence": {"overall": 0.8},
        "task_graph": {"tasks": [{"status": next(iter(TERMINAL_STATUSES))}]},
        "reflection": {},
        "observations": [],
    }
    assert reflection_mod.should_stop_adaptively(state) == "repository_understood"
