"""Tests for context compression strategies."""

from __future__ import annotations

import pytest

from agent.context.budgeting import allocate
from agent.context.compressor import NoCompression, SimpleCompression
from agent.context.models import (
    CompressionResult,
    ContextItem,
    ContextPurpose,
    ContextSource,
    TokenBudget,
)


def _item(content: str, source: ContextSource = ContextSource.Conversation, memory_id: str = "") -> ContextItem:
    from agent.context.budgeting import estimate
    return ContextItem(
        content=content,
        source_type=source,
        memory_id=memory_id,
        token_estimate=estimate(content),
    )


class TestNoCompression:
    def test_pass_through(self) -> None:
        nc = NoCompression()
        conv = (_item("hello"),)
        ret = (_item("ret", ContextSource.Retrieval),)
        mem = (_item("mem", ContextSource.Memory),)
        budget = allocate(8192, ContextPurpose.Chat)
        c2, r2, m2, result = nc.compress(conv, ret, mem, budget)
        assert c2 == conv
        assert r2 == ret
        assert m2 == mem
        assert result.strategy == "none"
        assert result.removed_items == ()

    def test_original_tokens_reported(self) -> None:
        nc = NoCompression()
        items = (_item("abc"),)
        budget = allocate(8192, ContextPurpose.Chat)
        _, _, _, result = nc.compress(items, (), (), budget)
        assert result.original_tokens == result.compressed_tokens


class TestSimpleCompression:
    def test_dedup_retrieval_keeps_first(self) -> None:
        sc = SimpleCompression()
        dup = _item("same content", ContextSource.Retrieval)
        budget = allocate(8192, ContextPurpose.Chat)
        _, ret_out, _, result = sc.compress((), (dup, dup), (), budget)
        assert len(ret_out) == 1
        assert len(result.removed_items) == 1

    def test_dedup_memory_by_id(self) -> None:
        sc = SimpleCompression()
        m1 = _item("mem text", ContextSource.Memory, memory_id="id-1")
        m2 = _item("mem text", ContextSource.Memory, memory_id="id-1")  # same id
        budget = allocate(8192, ContextPurpose.Chat)
        _, _, mem_out, result = sc.compress((), (), (m1, m2), budget)
        assert len(mem_out) == 1
        assert any("memory" in r for r in result.removed_items)

    def test_dedup_memory_by_content_hash_when_no_id(self) -> None:
        sc = SimpleCompression()
        m1 = _item("identical memory", ContextSource.Memory)
        m2 = _item("identical memory", ContextSource.Memory)
        budget = allocate(8192, ContextPurpose.Chat)
        _, _, mem_out, _ = sc.compress((), (), (m1, m2), budget)
        assert len(mem_out) == 1

    def test_truncates_oldest_conversation_first(self) -> None:
        sc = SimpleCompression()
        # Budget.conversation=3072 for Chat/8192. Create 10 large items.
        big = "x" * 1500  # ~375 tokens each
        conv = tuple(_item(big) for _ in range(10))
        budget = allocate(8192, ContextPurpose.Chat)
        conv_out, _, _, result = sc.compress(conv, (), (), budget)
        # Should have truncated some from the front
        assert len(conv_out) < len(conv)
        assert any("conversation" in r for r in result.removed_items)

    def test_strategy_label(self) -> None:
        sc = SimpleCompression()
        budget = allocate(8192, ContextPurpose.Chat)
        _, _, _, result = sc.compress((), (), (), budget)
        assert result.strategy == "simple"

    def test_removed_items_recorded(self) -> None:
        sc = SimpleCompression()
        dup = _item("dup", ContextSource.Retrieval)
        budget = allocate(8192, ContextPurpose.Chat)
        _, _, _, result = sc.compress((), (dup, dup), (), budget)
        assert len(result.removed_items) >= 1

    def test_provenance_preserved_for_kept_items(self) -> None:
        sc = SimpleCompression()
        item = _item("unique retrieval text", ContextSource.Retrieval)
        budget = allocate(8192, ContextPurpose.Chat)
        _, ret_out, _, _ = sc.compress((), (item,), (), budget)
        assert ret_out[0].content == item.content
        assert ret_out[0].source_type == ContextSource.Retrieval

    def test_no_removal_when_within_budget(self) -> None:
        sc = SimpleCompression()
        conv = (_item("short"),)
        ret = (_item("small", ContextSource.Retrieval),)
        mem = (_item("tiny", ContextSource.Memory),)
        budget = allocate(8192, ContextPurpose.Chat)
        conv_out, ret_out, mem_out, result = sc.compress(conv, ret, mem, budget)
        assert len(result.removed_items) == 0
        assert conv_out == conv
        assert ret_out == ret
        assert mem_out == mem
