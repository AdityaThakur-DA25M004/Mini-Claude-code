"""Tests for the shared V2.1 prompt-assembly path (agent/prompt_pipeline.py).

This is the single canonical enrichment path used by both the CLI (main.py) and
the evaluation runner, so it must (a) be a no-op with every flag off and (b)
never raise when a pipeline stage fails.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent import prompt_pipeline
from agent.prompt_pipeline import assemble_agent_prompt
from config import settings


@pytest.fixture(autouse=True)
def _all_flags_off(monkeypatch):
    """Default every V2.1 pipeline flag off so tests opt in explicitly."""
    monkeypatch.setattr(settings, "enable_repository_intelligence", False)
    monkeypatch.setattr(settings, "enable_planner_stack", False)
    monkeypatch.setattr(settings, "enable_context_manager", False)


def test_all_flags_off_returns_prompt_unchanged():
    assert assemble_agent_prompt("hello world") == "hello world"


def test_repo_intelligence_skipped_when_repo_path_none(monkeypatch):
    monkeypatch.setattr(settings, "enable_repository_intelligence", True)
    # repo_path=None → stage skipped even though the flag is on.
    assert assemble_agent_prompt("do a thing", repo_path=None) == "do a thing"


def test_repo_intelligence_skipped_when_path_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "enable_repository_intelligence", True)
    missing = tmp_path / "nope"
    assert assemble_agent_prompt("x", repo_path=missing) == "x"


def test_planner_stage_appends_when_enabled(monkeypatch):
    monkeypatch.setattr(settings, "enable_planner_stack", True)

    def fake_apply(prompt, run_id):
        return prompt + "\n\nSuggested approach:\n  1. step one"

    monkeypatch.setattr(prompt_pipeline, "_apply_planner_stack", fake_apply)
    out = assemble_agent_prompt("build feature")
    assert "Suggested approach" in out
    assert out.startswith("build feature")


def test_stage_failure_is_swallowed(monkeypatch):
    monkeypatch.setattr(settings, "enable_planner_stack", True)

    def boom(prompt, run_id):
        raise RuntimeError("planner exploded")

    monkeypatch.setattr(prompt_pipeline, "_apply_planner_stack", boom)
    # Must fall back to the prompt so far, never raise.
    assert assemble_agent_prompt("safe prompt") == "safe prompt"


def test_stages_compose_in_order(monkeypatch):
    monkeypatch.setattr(settings, "enable_planner_stack", True)
    monkeypatch.setattr(settings, "enable_context_manager", True)

    monkeypatch.setattr(
        prompt_pipeline, "_apply_planner_stack", lambda p, run_id: p + " +PLAN"
    )
    monkeypatch.setattr(
        prompt_pipeline,
        "_apply_context_manager",
        lambda p, run_id, session_id: p + " +CTX",
    )
    # Context manager runs last, so it sees the planner output.
    assert assemble_agent_prompt("base") == "base +PLAN +CTX"


def test_repo_intelligence_runs_on_real_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "enable_repository_intelligence", True)
    called: dict[str, Path] = {}

    def fake_repo(prompt, repo_path, run_id):
        called["path"] = repo_path
        return prompt + "\n\nKey symbols:\n  mod.py: foo"

    monkeypatch.setattr(prompt_pipeline, "_apply_repository_intelligence", fake_repo)
    out = assemble_agent_prompt("q", repo_path=tmp_path)
    assert called["path"] == tmp_path
    assert "Key symbols" in out
