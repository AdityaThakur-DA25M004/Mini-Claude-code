"""Tests for deterministic token budgeting."""

from __future__ import annotations

import pytest

from agent.context.budgeting import allocate, estimate, rebalance
from agent.context.models import ContextPurpose, TokenBudget


class TestEstimate:
    def test_empty_string(self) -> None:
        assert estimate("") == 0

    def test_four_chars_approx_one_token(self) -> None:
        assert estimate("abcd") == 1

    def test_minimum_one_token(self) -> None:
        assert estimate("x") == 1

    def test_longer_text(self) -> None:
        text = "a" * 400
        assert estimate(text) == 100

    def test_custom_chars_per_token(self) -> None:
        assert estimate("abcdefgh", chars_per_token=8) == 1
        assert estimate("abcdefghij", chars_per_token=5) == 2


class TestAllocate:
    @pytest.mark.parametrize("purpose", list(ContextPurpose))
    def test_sections_sum_to_total(self, purpose: ContextPurpose) -> None:
        budget = allocate(8192, purpose)
        section_sum = (
            budget.system_prompt + budget.conversation + budget.retrieval
            + budget.memory + budget.user_request + budget.reserved_output
        )
        assert section_sum == 8192, f"sum={section_sum} for purpose={purpose}"

    def test_total_matches_argument(self) -> None:
        for total in (1024, 4096, 16384):
            assert allocate(total, ContextPurpose.Chat).total == total

    def test_returns_token_budget(self) -> None:
        b = allocate(8192, ContextPurpose.Chat)
        assert isinstance(b, TokenBudget)

    def test_frozen_result(self) -> None:
        from pydantic import ValidationError
        b = allocate(8192, ContextPurpose.Chat)
        with pytest.raises((TypeError, ValidationError)):
            b.total = 0  # type: ignore[misc]

    def test_retrieval_purpose_has_larger_retrieval_share(self) -> None:
        chat = allocate(8192, ContextPurpose.Chat)
        ret = allocate(8192, ContextPurpose.Retrieval)
        assert ret.retrieval > chat.retrieval

    def test_chat_purpose_has_larger_conversation_share(self) -> None:
        chat = allocate(8192, ContextPurpose.Chat)
        retrieval = allocate(8192, ContextPurpose.Retrieval)
        assert chat.conversation > retrieval.conversation

    def test_deterministic(self) -> None:
        a = allocate(8192, ContextPurpose.Planning)
        b = allocate(8192, ContextPurpose.Planning)
        assert a == b


class TestRebalance:
    def test_no_deficit_returns_same(self) -> None:
        budget = allocate(8192, ContextPurpose.Chat)
        usage = {
            "system_prompt": 100,
            "conversation": 500,
            "retrieval": 200,
            "memory": 50,
            "user_request": 100,
        }
        rb = rebalance(budget, usage)
        assert rb == budget

    def test_surplus_redistributed_to_deficit(self) -> None:
        budget = allocate(8192, ContextPurpose.Chat)
        # Retrieval heavily used, conversation lightly used → surplus flows to retrieval
        usage = {
            "system_prompt": 50,
            "conversation": 100,
            "retrieval": budget.retrieval + 500,  # over budget
            "memory": 50,
            "user_request": 50,
        }
        rb = rebalance(budget, usage)
        assert rb.retrieval > budget.retrieval

    def test_reserved_output_unchanged(self) -> None:
        budget = allocate(8192, ContextPurpose.Chat)
        usage = {"retrieval": budget.retrieval + 1000}
        rb = rebalance(budget, usage)
        assert rb.reserved_output == budget.reserved_output
