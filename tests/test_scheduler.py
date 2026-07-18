"""Tests for ExecutionScheduler: ordering, coalescing, mode validation."""

from __future__ import annotations

import pytest

from agent.tools.exceptions import SchedulerError
from agent.tools.models import ExecutionMode, ToolInvocation
from agent.tools.scheduler import ExecutionScheduler


def _inv(name: str, args: dict | None = None) -> ToolInvocation:
    return ToolInvocation(tool_name=name, args=args or {})


class TestSchedule:
    def test_empty_list_returns_empty(self) -> None:
        assert ExecutionScheduler().schedule([]) == []

    def test_single_invocation_returned(self) -> None:
        inv = _inv("a")
        result = ExecutionScheduler().schedule([inv])
        assert result == [inv]

    def test_sequential_preserves_order(self) -> None:
        invs = [_inv("a"), _inv("b"), _inv("c")]
        result = ExecutionScheduler().schedule(invs, ExecutionMode.Sequential)
        assert [i.tool_name for i in result] == ["a", "b", "c"]

    def test_returns_new_list_not_mutated(self) -> None:
        invs = [_inv("a"), _inv("b")]
        result = ExecutionScheduler().schedule(invs)
        assert result is not invs

    def test_parallel_mode_raises(self) -> None:
        with pytest.raises(SchedulerError):
            ExecutionScheduler().schedule([_inv("a")], ExecutionMode.Parallel)

    def test_batch_mode_raises(self) -> None:
        with pytest.raises(SchedulerError):
            ExecutionScheduler().schedule([_inv("a")], ExecutionMode.Batch)

    def test_duration_is_fast(self) -> None:
        import time
        invs = [_inv(f"tool_{i}") for i in range(50)]
        t0 = time.perf_counter()
        ExecutionScheduler().schedule(invs)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        # Generous bound: scheduling is trivial work, so this only catches a
        # catastrophic (e.g. accidentally O(n^2)) regression. A tight wall-clock
        # threshold flakes on slow/loaded shared CI runners.
        assert elapsed_ms < 500.0


class TestCoalesce:
    def test_empty_returns_empty(self) -> None:
        assert ExecutionScheduler().coalesce([]) == []

    def test_no_duplicates_unchanged(self) -> None:
        invs = [_inv("a"), _inv("b")]
        assert len(ExecutionScheduler().coalesce(invs)) == 2

    def test_deduplicates_same_name_and_args(self) -> None:
        invs = [_inv("a", {"x": 1}), _inv("a", {"x": 1}), _inv("b")]
        result = ExecutionScheduler().coalesce(invs)
        assert len(result) == 2

    def test_preserves_first_occurrence(self) -> None:
        inv1 = _inv("a")
        inv2 = _inv("a")
        result = ExecutionScheduler().coalesce([inv1, inv2])
        assert result[0].invocation_id == inv1.invocation_id

    def test_different_args_not_deduplicated(self) -> None:
        invs = [_inv("a", {"x": 1}), _inv("a", {"x": 2})]
        result = ExecutionScheduler().coalesce(invs)
        assert len(result) == 2
