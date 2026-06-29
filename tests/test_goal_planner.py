"""Tests for GoalPlanner: intent detection, normalization, and Goal model."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent.planning.exceptions import GoalNormalizationError
from agent.planning.goal_planner import GoalPlanner
from agent.planning.models import Goal


class TestIntentDetection:
    def setup_method(self) -> None:
        self.planner = GoalPlanner()

    def test_rename_intent(self) -> None:
        goal = self.planner.plan("Rename AuthenticationService to AuthService")
        assert goal.intent == "rename"

    def test_fix_intent(self) -> None:
        goal = self.planner.plan("Fix the bug in payment processing")
        assert goal.intent == "fix"

    def test_debug_intent_is_fix(self) -> None:
        goal = self.planner.plan("Debug the login flow")
        assert goal.intent == "fix"

    def test_generate_intent(self) -> None:
        goal = self.planner.plan("Generate a new user management module")
        assert goal.intent == "generate"

    def test_implement_intent_is_generate(self) -> None:
        goal = self.planner.plan("Implement the payment gateway")
        assert goal.intent == "generate"

    def test_test_intent(self) -> None:
        goal = self.planner.plan("Write unit tests for the auth module")
        assert goal.intent == "test"

    def test_review_intent(self) -> None:
        goal = self.planner.plan("Review the database connection code")
        assert goal.intent == "review"

    def test_refactor_intent(self) -> None:
        goal = self.planner.plan("Refactor the payment module to reduce complexity")
        assert goal.intent == "refactor"

    def test_chat_intent_fallback(self) -> None:
        goal = self.planner.plan("What does this function do?")
        assert goal.intent == "chat"

    def test_general_question_is_chat(self) -> None:
        goal = self.planner.plan("Explain how the codebase is structured")
        assert goal.intent == "chat"


class TestContextPurposeMapping:
    def setup_method(self) -> None:
        self.planner = GoalPlanner()

    def test_rename_maps_to_editing(self) -> None:
        assert self.planner.plan("Rename Foo to Bar").context_purpose == "Editing"

    def test_fix_maps_to_editing(self) -> None:
        assert self.planner.plan("Fix the login bug").context_purpose == "Editing"

    def test_generate_maps_to_planning(self) -> None:
        assert self.planner.plan("Generate a new module").context_purpose == "Planning"

    def test_test_maps_to_testing(self) -> None:
        assert self.planner.plan("Write unit tests for auth").context_purpose == "Testing"

    def test_review_maps_to_review(self) -> None:
        assert self.planner.plan("Review the auth module").context_purpose == "Review"

    def test_chat_maps_to_chat(self) -> None:
        assert self.planner.plan("What is this file?").context_purpose == "Chat"


class TestNormalization:
    def setup_method(self) -> None:
        self.planner = GoalPlanner()

    def test_normalized_is_lowercase(self) -> None:
        goal = self.planner.plan("FIX THE BUG IN AUTH")
        assert goal.normalized == goal.normalized.lower()

    def test_normalized_no_trailing_period(self) -> None:
        goal = self.planner.plan("Fix the login bug.")
        assert not goal.normalized.endswith(".")

    def test_normalized_collapses_whitespace(self) -> None:
        goal = self.planner.plan("fix   the   bug")
        assert "  " not in goal.normalized

    def test_raw_input_preserved(self) -> None:
        raw = "Fix THE BUG."
        goal = self.planner.plan(raw)
        assert goal.raw_input == raw.strip()


class TestGoalModel:
    def setup_method(self) -> None:
        self.planner = GoalPlanner()

    def test_unique_goal_ids(self) -> None:
        g1 = self.planner.plan("fix bug")
        g2 = self.planner.plan("fix bug")
        assert g1.goal_id != g2.goal_id

    def test_goal_id_prefix(self) -> None:
        goal = self.planner.plan("fix bug")
        assert goal.goal_id.startswith("goal_")

    def test_correlation_id_passthrough(self) -> None:
        goal = self.planner.plan("fix bug", correlation_id="corr_abc")
        assert goal.correlation_id == "corr_abc"

    def test_auto_correlation_id(self) -> None:
        goal = self.planner.plan("fix bug")
        assert goal.correlation_id.startswith("corr_")

    def test_schema_version(self) -> None:
        goal = self.planner.plan("fix bug")
        assert goal.schema_version == 1

    def test_goal_is_frozen(self) -> None:
        goal = self.planner.plan("fix bug")
        with pytest.raises((TypeError, ValidationError)):
            goal.intent = "rename"  # type: ignore[misc]

    def test_empty_input_raises(self) -> None:
        with pytest.raises(GoalNormalizationError):
            self.planner.plan("   ")

    def test_metadata_stored(self) -> None:
        goal = self.planner.plan("fix bug", metadata={"ticket": "PROJ-123"})
        assert goal.metadata["ticket"] == "PROJ-123"
