"""Tests for TaskDecomposer: intent-to-Task DAG conversion."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent.planning.goal_planner import GoalPlanner
from agent.planning.models import TaskStatus, TaskType
from agent.planning.task_decomposer import TaskDecomposer
from agent.planning.validators import validate_dag


def _goal(text: str):
    return GoalPlanner().plan(text)


class TestDecompositionByIntent:
    def setup_method(self) -> None:
        self.decomposer = TaskDecomposer()

    def test_chat_produces_retrieve_task(self) -> None:
        tasks = self.decomposer.decompose(_goal("What does this code do?"))
        assert any(t.task_type == TaskType.Retrieve for t in tasks)

    def test_rename_produces_locate_and_edit(self) -> None:
        tasks = self.decomposer.decompose(_goal("Rename AuthService to AuthenticationService"))
        types = [t.task_type for t in tasks]
        assert TaskType.Locate in types
        assert TaskType.Edit in types

    def test_rename_produces_test_task(self) -> None:
        tasks = self.decomposer.decompose(_goal("Rename Foo to Bar"))
        types = [t.task_type for t in tasks]
        assert TaskType.Test in types

    def test_fix_produces_locate_edit_test_verify(self) -> None:
        tasks = self.decomposer.decompose(_goal("Fix the bug in login"))
        types = [t.task_type for t in tasks]
        assert TaskType.Locate in types
        assert TaskType.Edit in types
        assert TaskType.Test in types
        assert TaskType.Verify in types

    def test_generate_produces_generate_and_test(self) -> None:
        tasks = self.decomposer.decompose(_goal("Generate a new module"))
        types = [t.task_type for t in tasks]
        assert TaskType.Generate in types
        assert TaskType.Test in types

    def test_test_produces_test_task(self) -> None:
        tasks = self.decomposer.decompose(_goal("Write unit tests for auth"))
        types = [t.task_type for t in tasks]
        assert TaskType.Test in types

    def test_review_produces_review_task(self) -> None:
        tasks = self.decomposer.decompose(_goal("Review the database code"))
        types = [t.task_type for t in tasks]
        assert TaskType.Review in types

    def test_refactor_produces_multiple_tasks(self) -> None:
        tasks = self.decomposer.decompose(_goal("Refactor the payment module"))
        assert len(tasks) >= 3


class TestDAGProperties:
    def setup_method(self) -> None:
        self.decomposer = TaskDecomposer()

    def test_all_intents_form_valid_dag(self) -> None:
        for text in [
            "Rename Foo", "Fix the bug", "Generate module",
            "Write tests", "Review code", "Refactor module", "What does this do?",
        ]:
            tasks = self.decomposer.decompose(_goal(text))
            validate_dag(list(tasks))  # must not raise

    def test_dependency_targets_exist(self) -> None:
        tasks = self.decomposer.decompose(_goal("Fix the bug in auth"))
        task_ids = {t.task_id for t in tasks}
        for task in tasks:
            for dep in task.depends_on:
                assert dep in task_ids, f"task {task.task_id} depends on unknown {dep}"


class TestTaskFields:
    def setup_method(self) -> None:
        self.decomposer = TaskDecomposer()

    def test_all_tasks_have_goal_id(self) -> None:
        goal = _goal("Fix bug in auth")
        tasks = self.decomposer.decompose(goal)
        assert all(t.goal_id == goal.goal_id for t in tasks)

    def test_all_tasks_have_correlation_id(self) -> None:
        goal = _goal("Fix bug in auth")
        tasks = self.decomposer.decompose(goal)
        assert all(t.correlation_id == goal.correlation_id for t in tasks)

    def test_default_status_is_pending(self) -> None:
        tasks = self.decomposer.decompose(_goal("Fix bug"))
        assert all(t.status == TaskStatus.Pending for t in tasks)

    def test_unique_task_ids(self) -> None:
        tasks = self.decomposer.decompose(_goal("Fix bug in auth"))
        ids = [t.task_id for t in tasks]
        assert len(ids) == len(set(ids))

    def test_task_id_prefix(self) -> None:
        tasks = self.decomposer.decompose(_goal("Fix bug"))
        assert all(t.task_id.startswith("task_") for t in tasks)

    def test_result_is_tuple(self) -> None:
        tasks = self.decomposer.decompose(_goal("Fix bug"))
        assert isinstance(tasks, tuple)

    def test_tasks_are_frozen(self) -> None:
        tasks = self.decomposer.decompose(_goal("Fix bug"))
        with pytest.raises((TypeError, ValidationError)):
            tasks[0].status = TaskStatus.Running  # type: ignore[misc]

    def test_schema_version(self) -> None:
        tasks = self.decomposer.decompose(_goal("Fix bug"))
        assert all(t.schema_version == 1 for t in tasks)
