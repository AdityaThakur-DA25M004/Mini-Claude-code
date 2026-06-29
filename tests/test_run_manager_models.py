"""Tests for Run Manager immutable models."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent.run_manager.models import BudgetState, Run, RunCheckpoint, RunState


class TestRunState:
    def test_all_twelve_states_present(self) -> None:
        expected = {
            "Pending", "Planning", "Retrieving", "WaitingApproval", "Editing",
            "Testing", "Reviewing", "Verifying", "Paused", "Completed",
            "Failed", "Cancelled",
        }
        assert {s.value for s in RunState} == expected

    def test_state_is_str_enum(self) -> None:
        assert RunState.Pending == "Pending"


class TestRun:
    def test_defaults(self) -> None:
        run = Run(session_id="s1")
        assert run.run_id.startswith("run_")
        assert run.state is RunState.Pending
        assert run.schema_version == 1
        assert run.metadata == {}
        assert isinstance(run.budget, BudgetState)

    def test_is_frozen(self) -> None:
        run = Run(session_id="s1")
        with pytest.raises(ValidationError):
            run.state = RunState.Planning  # type: ignore[misc]

    def test_with_state_returns_new_object(self) -> None:
        run = Run(session_id="s1")
        moved = run.with_state(RunState.Planning)
        assert moved is not run
        assert run.state is RunState.Pending  # original untouched
        assert moved.state is RunState.Planning
        assert moved.updated_at >= run.updated_at

    def test_with_state_records_paused_from(self) -> None:
        run = Run(session_id="s1").with_state(RunState.Planning).with_state(RunState.Editing)
        paused = run.with_state(RunState.Paused)
        assert paused.paused_from is RunState.Editing

    def test_with_state_clears_paused_from_on_resume(self) -> None:
        editing = Run(session_id="s1").with_state(RunState.Planning).with_state(RunState.Editing)
        paused = editing.with_state(RunState.Paused)
        resumed = paused.with_state(RunState.Editing)
        assert resumed.paused_from is None

    def test_with_state_applies_extra_changes(self) -> None:
        run = Run(session_id="s1").with_state(RunState.Planning)
        failed = run.with_state(RunState.Failed, failure_reason="boom")
        assert failed.failure_reason == "boom"

    def test_serialization_roundtrip(self) -> None:
        run = Run(session_id="s1", goal="do thing", metadata={"k": "v"})
        restored = Run.model_validate_json(run.model_dump_json())
        assert restored == run


class TestRunCheckpoint:
    def test_defaults(self) -> None:
        cp = RunCheckpoint(run_id="run_x", state=RunState.Editing)
        assert cp.checkpoint_id.startswith("ckpt_")
        assert cp.schema_version == 1
        assert cp.graph_state == {}

    def test_is_frozen(self) -> None:
        cp = RunCheckpoint(run_id="run_x", state=RunState.Editing)
        with pytest.raises(ValidationError):
            cp.state = RunState.Testing  # type: ignore[misc]

    def test_roundtrip(self) -> None:
        cp = RunCheckpoint(
            run_id="run_x", state=RunState.Editing, graph_state={"messages": [1, 2]}
        )
        restored = RunCheckpoint.model_validate_json(cp.model_dump_json())
        assert restored == cp


class TestBudgetState:
    def test_defaults_and_frozen(self) -> None:
        b = BudgetState()
        assert (b.token_used, b.cost_usd, b.latency_ms, b.retry_count) == (0, 0.0, 0.0, 0)
        with pytest.raises(ValidationError):
            b.token_used = 5  # type: ignore[misc]
