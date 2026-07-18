"""Tests for Context Manager immutable models."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent.context.models import (
    CompressionResult,
    ContextBundle,
    ContextItem,
    ContextPurpose,
    ContextSource,
    TokenBudget,
)


class TestContextItem:
    def test_frozen_rejects_mutation(self) -> None:
        item = ContextItem(content="hello", source_type=ContextSource.Retrieval)
        with pytest.raises((TypeError, ValidationError)):
            item.content = "mutated"  # type: ignore[misc]

    def test_defaults(self) -> None:
        item = ContextItem(content="x", source_type=ContextSource.Conversation)
        assert item.score == 1.0
        assert item.source_id == ""
        assert item.token_estimate == 0
        assert item.metadata == {}

    def test_all_sources_valid(self) -> None:
        for src in ContextSource:
            item = ContextItem(content="c", source_type=src)
            assert item.source_type is src


class TestTokenBudget:
    def test_frozen(self) -> None:
        b = TokenBudget()
        with pytest.raises((TypeError, ValidationError)):
            b.total = 99999  # type: ignore[misc]

    def test_defaults_sum_to_total(self) -> None:
        b = TokenBudget()
        section_sum = (
            b.system_prompt + b.conversation + b.retrieval
            + b.memory + b.user_request + b.reserved_output
        )
        assert section_sum == b.total

    def test_model_copy_produces_new_instance(self) -> None:
        b = TokenBudget(total=4096)
        b2 = b.model_copy(update={"conversation": 1000})
        assert b2.conversation == 1000
        assert b.conversation == 3072  # original unchanged


class TestCompressionResult:
    def test_list_coerced_to_tuple(self) -> None:
        cr = CompressionResult(removed_items=["a", "b"])  # type: ignore[arg-type]
        assert isinstance(cr.removed_items, tuple)
        assert cr.removed_items == ("a", "b")

    def test_frozen(self) -> None:
        cr = CompressionResult()
        with pytest.raises((TypeError, ValidationError)):
            cr.strategy = "changed"  # type: ignore[misc]


class TestContextBundle:
    def test_frozen(self) -> None:
        bundle = ContextBundle()
        with pytest.raises((TypeError, ValidationError)):
            bundle.assembled_prompt = "hacked"  # type: ignore[misc]

    def test_list_fields_coerced_to_tuple(self) -> None:
        item = ContextItem(content="c", source_type=ContextSource.Memory)
        bundle = ContextBundle(
            conversation=[item],  # type: ignore[arg-type]
            retrieval_items=[item],  # type: ignore[arg-type]
            memory_items=[item],  # type: ignore[arg-type]
            provenance=[item],  # type: ignore[arg-type]
        )
        assert isinstance(bundle.conversation, tuple)
        assert isinstance(bundle.retrieval_items, tuple)
        assert isinstance(bundle.memory_items, tuple)
        assert isinstance(bundle.provenance, tuple)

    def test_equality(self) -> None:
        # Pin created_at: it defaults to time.time(), and on a fine-grained clock
        # (Linux CI) two separate constructions get different timestamps, so this
        # would flake. The test's intent is structural equality, not wall-clock.
        ts = 1_700_000_000.0
        b1 = ContextBundle(bundle_id="ctx_abc", run_id="r1", assembled_prompt="hello", created_at=ts)
        b2 = ContextBundle(bundle_id="ctx_abc", run_id="r1", assembled_prompt="hello", created_at=ts)
        assert b1 == b2

    def test_schema_version(self) -> None:
        assert ContextBundle().schema_version == 1

    def test_all_purposes_valid(self) -> None:
        for purpose in ContextPurpose:
            bundle = ContextBundle(purpose=purpose)
            assert bundle.purpose is purpose

    def test_bundle_id_unique(self) -> None:
        ids = {ContextBundle().bundle_id for _ in range(10)}
        assert len(ids) == 10

    def test_bundle_has_run_id(self) -> None:
        b = ContextBundle(run_id="run_xyz")
        assert b.run_id == "run_xyz"
