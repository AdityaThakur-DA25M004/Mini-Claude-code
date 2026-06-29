"""Tests for RecoveryPlanner: strategy selection and RecoveryPlan model."""

from __future__ import annotations

import time

import pytest
from pydantic import ValidationError

from agent.planning.execution_planner import ExecutionPlanner
from agent.planning.goal_planner import GoalPlanner
from agent.planning.models import Task, TaskType
from agent.planning.recovery_planner import MAX_ATTEMPTS, RecoveryPlanner
from agent.planning.task_decomposer import TaskDecomposer


def _setup(text: str):
    goal  = GoalPlanner().plan(text)
    tasks = TaskDecomposer().decompose(goal)
    plan  = ExecutionPlanner().plan(goal, tasks)
    return goal, plan


def _task(task_type: TaskType, goal_id: str = "goal_1") -> Task:
    now = time.time()
    return Task(
        goal_id=goal_id,
        correlation_id="corr_1",
        task_type=task_type,
        description=f"Task: {task_type.value}",
        created_at=now,
        updated_at=now,
    )


class TestStrategyByTaskType:
    def setup_method(self) -> None:
        self.planner = RecoveryPlanner()

    def test_retrieve_failure_alternative(self) -> None:
        goal, plan = _setup("What does this do?")
        task = _task(TaskType.Retrieve, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.strategy == "alternative"

    def test_locate_failure_alternative(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Locate, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.strategy == "alternative"

    def test_edit_failure_retry(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.strategy == "retry"

    def test_test_failure_retry(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Test, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=1)
        assert r.strategy == "retry"

    def test_verify_failure_abort(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Verify, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.strategy == "abort"

    def test_review_failure_skip(self) -> None:
        goal, plan = _setup("Review code")
        task = _task(TaskType.Review, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.strategy == "skip"

    def test_max_attempts_overrides_strategy(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=MAX_ATTEMPTS)
        assert r.strategy == "abort"

    def test_beyond_max_attempts_is_abort(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=MAX_ATTEMPTS + 5)
        assert r.strategy == "abort"


class TestRecoveryPlanModel:
    def setup_method(self) -> None:
        self.planner = RecoveryPlanner()

    def test_goal_id_propagated(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.goal_id == goal.goal_id

    def test_correlation_id_propagated(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.correlation_id == goal.correlation_id

    def test_failed_task_id_recorded(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.failed_task_id == task.task_id

    def test_max_attempts_on_model(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.max_attempts == MAX_ATTEMPTS

    def test_recovery_plan_is_frozen(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        with pytest.raises((TypeError, ValidationError)):
            r.strategy = "skip"  # type: ignore[misc]

    def test_unique_recovery_ids(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r1 = self.planner.recover(goal, plan, task, attempt=0)
        r2 = self.planner.recover(goal, plan, task, attempt=0)
        assert r1.recovery_id != r2.recovery_id

    def test_schema_version(self) -> None:
        goal, plan = _setup("Fix bug")
        task = _task(TaskType.Edit, goal.goal_id)
        r = self.planner.recover(goal, plan, task, attempt=0)
        assert r.schema_version == 1
