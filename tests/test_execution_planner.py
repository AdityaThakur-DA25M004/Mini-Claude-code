"""Tests for ExecutionPlanner: ordering, risk scoring, token estimation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent.planning.execution_planner import ExecutionPlanner
from agent.planning.goal_planner import GoalPlanner
from agent.planning.models import ExecutionPlan, PlanStatus
from agent.planning.task_decomposer import TaskDecomposer


def _plan_for(text: str) -> ExecutionPlan:
    goal  = GoalPlanner().plan(text)
    tasks = TaskDecomposer().decompose(goal)
    return ExecutionPlanner().plan(goal, tasks)


class TestExecutionPlannerBasics:
    def setup_method(self) -> None:
        self.planner    = ExecutionPlanner()
        self.goal_plan  = GoalPlanner()
        self.decomposer = TaskDecomposer()

    def test_returns_execution_plan(self) -> None:
        assert isinstance(_plan_for("Fix bug in auth"), ExecutionPlan)

    def test_status_is_ready(self) -> None:
        assert _plan_for("Fix bug").status == PlanStatus.Ready

    def test_empty_tasks_returns_ready_plan(self) -> None:
        goal = self.goal_plan.plan("Rename Foo")
        plan = self.planner.plan(goal, ())
        assert plan.status == PlanStatus.Ready
        assert plan.execution_order == ()

    def test_plan_is_frozen(self) -> None:
        plan = _plan_for("Fix bug")
        with pytest.raises((TypeError, ValidationError)):
            plan.status = PlanStatus.Failed  # type: ignore[misc]

    def test_plan_id_prefix(self) -> None:
        plan = _plan_for("Fix bug")
        assert plan.plan_id.startswith("plan_")

    def test_unique_plan_ids(self) -> None:
        goal  = self.goal_plan.plan("Fix bug")
        tasks = self.decomposer.decompose(goal)
        p1 = self.planner.plan(goal, tasks)
        p2 = self.planner.plan(goal, tasks)
        assert p1.plan_id != p2.plan_id

    def test_schema_version(self) -> None:
        assert _plan_for("Fix bug").schema_version == 1


class TestExecutionOrder:
    def setup_method(self) -> None:
        self.planner    = ExecutionPlanner()
        self.goal_plan  = GoalPlanner()
        self.decomposer = TaskDecomposer()

    def test_order_covers_all_tasks(self) -> None:
        goal  = self.goal_plan.plan("Fix bug in auth")
        tasks = self.decomposer.decompose(goal)
        plan  = self.planner.plan(goal, tasks)
        assert set(plan.execution_order) == {t.task_id for t in tasks}

    def test_order_respects_dependencies(self) -> None:
        goal  = self.goal_plan.plan("Rename Foo to Bar")
        tasks = self.decomposer.decompose(goal)
        plan  = self.planner.plan(goal, tasks)

        pos      = {tid: i for i, tid in enumerate(plan.execution_order)}
        task_map = {t.task_id: t for t in tasks}

        for task in tasks:
            for dep in task.depends_on:
                if dep in pos:
                    assert pos[dep] < pos[task.task_id], (
                        f"dep {dep} must precede {task.task_id}"
                    )


class TestRiskAndTokens:
    def setup_method(self) -> None:
        self.planner    = ExecutionPlanner()
        self.goal_plan  = GoalPlanner()
        self.decomposer = TaskDecomposer()

    def test_risk_score_in_range(self) -> None:
        plan = _plan_for("Fix the critical bug in payments")
        assert 0.0 <= plan.risk_score <= 1.0

    def test_risk_score_is_max_of_tasks(self) -> None:
        goal  = self.goal_plan.plan("Fix bug")
        tasks = self.decomposer.decompose(goal)
        plan  = self.planner.plan(goal, tasks)
        assert plan.risk_score == max(t.risk_score for t in tasks)

    def test_estimated_tokens_is_sum(self) -> None:
        goal  = self.goal_plan.plan("Fix bug")
        tasks = self.decomposer.decompose(goal)
        plan  = self.planner.plan(goal, tasks)
        assert plan.estimated_total_tokens == sum(t.estimated_tokens for t in tasks)


class TestIdPropagation:
    def setup_method(self) -> None:
        self.planner    = ExecutionPlanner()
        self.goal_plan  = GoalPlanner()
        self.decomposer = TaskDecomposer()

    def test_goal_id_propagated(self) -> None:
        goal  = self.goal_plan.plan("Fix bug")
        tasks = self.decomposer.decompose(goal)
        plan  = self.planner.plan(goal, tasks)
        assert plan.goal_id == goal.goal_id

    def test_correlation_id_propagated(self) -> None:
        goal  = self.goal_plan.plan("Fix bug", correlation_id="corr_test")
        tasks = self.decomposer.decompose(goal)
        plan  = self.planner.plan(goal, tasks)
        assert plan.correlation_id == "corr_test"
