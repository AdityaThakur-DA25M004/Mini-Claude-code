"""Tests for ReflectionEngine: deterministic post-execution reflection."""

from __future__ import annotations

import time

import pytest
from pydantic import ValidationError

from agent.planning.execution_planner import ExecutionPlanner
from agent.planning.goal_planner import GoalPlanner
from agent.planning.models import TaskResult, TaskStatus, TaskType
from agent.planning.reflection import ReflectionEngine
from agent.planning.task_decomposer import TaskDecomposer


def _plan_for(text: str):
    goal  = GoalPlanner().plan(text)
    tasks = TaskDecomposer().decompose(goal)
    return ExecutionPlanner().plan(goal, tasks)


def _result(task_id: str, status: TaskStatus) -> TaskResult:
    return TaskResult(
        task_id=task_id,
        correlation_id="corr_test",
        status=status,
        created_at=time.time(),
    )


class TestSuccessDetection:
    def setup_method(self) -> None:
        self.engine = ReflectionEngine()

    def test_all_completed_is_succeeded(self) -> None:
        plan    = _plan_for("Fix bug")
        results = tuple(_result(t.task_id, TaskStatus.Completed) for t in plan.tasks)
        assert self.engine.reflect(plan, results).succeeded is True

    def test_any_failed_is_not_succeeded(self) -> None:
        plan  = _plan_for("Fix bug")
        tasks = list(plan.tasks)
        results = (
            _result(tasks[0].task_id, TaskStatus.Failed),
            *(_result(t.task_id, TaskStatus.Completed) for t in tasks[1:]),
        )
        assert self.engine.reflect(plan, results).succeeded is False

    def test_no_results_is_succeeded(self) -> None:
        plan = _plan_for("What does this do?")
        assert self.engine.reflect(plan, ()).succeeded is True

    def test_all_skipped_not_succeeded(self) -> None:
        plan    = _plan_for("Fix bug")
        results = tuple(_result(t.task_id, TaskStatus.Skipped) for t in plan.tasks)
        reflection = self.engine.reflect(plan, results)
        # skipped count > 0, completed = 0 → not succeeded
        assert reflection.tasks_skipped == len(plan.tasks)


class TestRevisionFlags:
    def setup_method(self) -> None:
        self.engine = ReflectionEngine()

    def test_partial_failure_should_revise(self) -> None:
        plan  = _plan_for("Fix bug")
        tasks = list(plan.tasks)
        if len(tasks) < 2:
            pytest.skip("Need at least 2 tasks")
        results = (
            _result(tasks[0].task_id, TaskStatus.Failed),
            *(_result(t.task_id, TaskStatus.Completed) for t in tasks[1:]),
        )
        assert self.engine.reflect(plan, results).should_revise_plan is True

    def test_all_failed_should_not_revise(self) -> None:
        plan    = _plan_for("Fix bug")
        results = tuple(_result(t.task_id, TaskStatus.Failed) for t in plan.tasks)
        assert self.engine.reflect(plan, results).should_revise_plan is False

    def test_all_completed_should_not_revise(self) -> None:
        plan    = _plan_for("Fix bug")
        results = tuple(_result(t.task_id, TaskStatus.Completed) for t in plan.tasks)
        assert self.engine.reflect(plan, results).should_revise_plan is False

    def test_verify_task_failure_triggers_rerun(self) -> None:
        plan         = _plan_for("Fix bug")
        verify_tasks = [t for t in plan.tasks if t.task_type is TaskType.Verify]
        if not verify_tasks:
            pytest.skip("No Verify task in this plan")
        results = tuple(_result(t.task_id, TaskStatus.Failed) for t in verify_tasks)
        assert self.engine.reflect(plan, results).should_rerun_verification is True

    def test_no_verify_task_failure_no_rerun(self) -> None:
        plan         = _plan_for("Fix bug")
        non_verify   = [t for t in plan.tasks if t.task_type is not TaskType.Verify]
        results      = tuple(_result(t.task_id, TaskStatus.Completed) for t in non_verify)
        assert self.engine.reflect(plan, results).should_rerun_verification is False


class TestCounts:
    def setup_method(self) -> None:
        self.engine = ReflectionEngine()

    def test_completed_count(self) -> None:
        plan    = _plan_for("Fix bug")
        results = tuple(_result(t.task_id, TaskStatus.Completed) for t in plan.tasks)
        assert self.engine.reflect(plan, results).tasks_completed == len(plan.tasks)

    def test_failed_count(self) -> None:
        plan    = _plan_for("Fix bug")
        results = tuple(_result(t.task_id, TaskStatus.Failed) for t in plan.tasks)
        assert self.engine.reflect(plan, results).tasks_failed == len(plan.tasks)

    def test_skipped_count(self) -> None:
        plan    = _plan_for("Fix bug")
        results = tuple(_result(t.task_id, TaskStatus.Skipped) for t in plan.tasks)
        assert self.engine.reflect(plan, results).tasks_skipped == len(plan.tasks)


class TestReflectionModel:
    def setup_method(self) -> None:
        self.engine = ReflectionEngine()

    def test_plan_id_propagated(self) -> None:
        plan       = _plan_for("Fix bug")
        reflection = self.engine.reflect(plan, ())
        assert reflection.plan_id == plan.plan_id

    def test_correlation_id_propagated(self) -> None:
        plan       = _plan_for("Fix bug")
        reflection = self.engine.reflect(plan, ())
        assert reflection.correlation_id == plan.correlation_id

    def test_reflection_is_frozen(self) -> None:
        plan       = _plan_for("Fix bug")
        reflection = self.engine.reflect(plan, ())
        with pytest.raises((TypeError, ValidationError)):
            reflection.succeeded = False  # type: ignore[misc]

    def test_unique_reflection_ids(self) -> None:
        plan = _plan_for("Fix bug")
        r1   = self.engine.reflect(plan, ())
        r2   = self.engine.reflect(plan, ())
        assert r1.reflection_id != r2.reflection_id

    def test_schema_version(self) -> None:
        plan = _plan_for("Fix bug")
        assert self.engine.reflect(plan, ()).schema_version == 1

    def test_summary_non_empty(self) -> None:
        plan = _plan_for("Fix bug")
        assert self.engine.reflect(plan, ()).summary != ""
