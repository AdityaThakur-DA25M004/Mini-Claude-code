"""Tests for Repository Intelligence 2.0 — the Repository Advisor.

Deterministic and offline: they parse a small in-memory repo and assert the
advisor recommends, scores coverage, and builds an architectural overview
without any LLM or network access.
"""

from __future__ import annotations

import pytest

from agent.repository.advisor_models import (
    ExplorationStrategy,
    RecommendationKind,
)
from agent.repository.exploration import choose_strategy
from agent.repository.manager import RepositoryManager

AUTH_SOURCE = '''\
"""Authentication module."""


def login(user, password):
    return check_password(user, password)


def check_password(user, password):
    return True


class SessionManager:
    """Manages sessions."""

    def create(self, user):
        return {"user": user}
'''

APP_SOURCE = '''\
"""Application entry point."""

from auth import login


def handle_request(user, password):
    return login(user, password)
'''

TEST_SOURCE = '''\
from auth import login


def test_login():
    assert login("a", "b")
'''


@pytest.fixture()
def repo_root(tmp_path):
    (tmp_path / "auth.py").write_text(AUTH_SOURCE, encoding="utf-8")
    (tmp_path / "app.py").write_text(APP_SOURCE, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_auth.py").write_text(TEST_SOURCE, encoding="utf-8")
    return tmp_path


@pytest.fixture()
def manager(repo_root):
    mgr = RepositoryManager()
    mgr.parse_repository(repo_root)
    return mgr


# ── Requirement 1: recommendations ────────────────────────────────────────────

def test_recommend_returns_ranked_multi_kind(manager):
    result = manager.recommend("login authentication", task_type="fix")
    assert result.recommendations, "advisor produced no recommendations"
    kinds = {r.kind for r in result.recommendations}
    # login is a function relevant to the objective — expect a function recommendation.
    assert RecommendationKind.Function in kinds
    # Confidences are normalized and ranked descending.
    confs = [r.confidence for r in result.recommendations]
    assert confs == sorted(confs, reverse=True)
    assert all(0.0 <= c <= 1.0 for c in confs)


def test_recommend_targets_the_relevant_symbol(manager):
    result = manager.recommend("login", task_type="fix")
    functions = result.by_kind(RecommendationKind.Function)
    assert any("login" in r.target for r in functions)


def test_recommend_excludes_explored_files(manager):
    explored = {"file:auth.py", "symbol:login"}
    result = manager.recommend("login", task_type="fix", explored=explored)
    file_recs = result.by_kind(RecommendationKind.File)
    assert all("auth.py" not in r.target for r in file_recs)
    # login itself is explored → the auth.login symbol is not re-recommended
    # (a distinct symbol like tests.test_auth.test_login may still appear).
    assert all(r.target != "auth.login" for r in result.by_kind(RecommendationKind.Function))


def test_recommend_edit_locations_carry_risk(manager):
    result = manager.recommend("check_password", task_type="fix")
    edits = result.by_kind(RecommendationKind.EditLocation)
    assert edits
    assert all("risk" in r.signals for r in edits)


def test_recommend_finds_relevant_tests(manager):
    result = manager.recommend("login", task_type="test")
    tests = result.by_kind(RecommendationKind.Test)
    assert any("test_auth.py" in r.target for r in tests)


# ── Requirement 2: coverage ───────────────────────────────────────────────────

def test_coverage_reflects_explored(manager):
    empty = manager.coverage(set())
    assert empty.repository_coverage == 0.0
    assert empty.explored_files == 0

    partial = manager.coverage({"file:auth.py"})
    assert partial.explored_files >= 1
    assert partial.repository_coverage > 0.0


def test_coverage_lists_unexplored_high_value(manager):
    report = manager.coverage(set())
    # auth.py is imported + heavily called → high value and unexplored.
    assert any("auth.py" in p for p in report.unexplored_high_value)


# ── Requirement 5: architectural overview ─────────────────────────────────────

def test_overview_identifies_structure(manager):
    overview = manager.architectural_overview(objective="login")
    assert overview.important_files
    assert any("auth.py" in f for f in overview.important_files)
    # app.py imports auth but nothing imports it → entry point.
    assert any("app.py" in e for e in overview.entry_points)
    assert overview.suggested_edit_scope


# ── Requirement 6: strategy selection ─────────────────────────────────────────

def test_choose_strategy_by_task_type(manager):
    cov = manager.coverage(set())
    assert choose_strategy("fix", cov, "login") is ExplorationStrategy.EditVerification
    assert choose_strategy("test", cov, "login") is ExplorationStrategy.TestDiscovery
    assert choose_strategy("", cov, "x") is ExplorationStrategy.BreadthFirst
    assert choose_strategy("", cov, "trace the login flow end to end") is ExplorationStrategy.Focused


# ── Requirement 7: enough understanding ───────────────────────────────────────

def test_understanding_sufficient_transitions(manager):
    assert manager.coverage(set()).understanding_sufficient is False
    full = manager.coverage({"file:auth.py", "file:app.py"})
    assert full.understanding_sufficient is True
