"""Context compression implementations.

Compressors reduce context size when token budgets are exceeded. All
implementations preserve provenance of what was removed so diagnostics and
replay remain accurate.

Protocol
--------
ContextCompressor — the injectable interface

Implementations
---------------
NoCompression     — pass-through; nothing is removed
SimpleCompression — dedup retrieval snippets, dedup memories, truncate oldest
                    conversation items; no summarization models required
"""

from __future__ import annotations

import hashlib
from typing import Any, Protocol, runtime_checkable

from agent.context.budgeting import estimate
from agent.context.models import (
    CompressionResult,
    ContextItem,
    TokenBudget,
)


@runtime_checkable
class ContextCompressor(Protocol):
    """Reduce context items to fit within the token budget."""

    def compress(
        self,
        conversation: tuple[ContextItem, ...],
        retrieval_items: tuple[ContextItem, ...],
        memory_items: tuple[ContextItem, ...],
        budget: TokenBudget,
    ) -> tuple[
        tuple[ContextItem, ...],  # compressed conversation
        tuple[ContextItem, ...],  # compressed retrieval
        tuple[ContextItem, ...],  # compressed memory
        CompressionResult,
    ]: ...


class NoCompression:
    """Pass-through compressor: returns items unchanged."""

    def compress(
        self,
        conversation: tuple[ContextItem, ...],
        retrieval_items: tuple[ContextItem, ...],
        memory_items: tuple[ContextItem, ...],
        budget: TokenBudget,
    ) -> tuple[
        tuple[ContextItem, ...],
        tuple[ContextItem, ...],
        tuple[ContextItem, ...],
        CompressionResult,
    ]:
        original = (
            sum(i.token_estimate for i in conversation)
            + sum(i.token_estimate for i in retrieval_items)
            + sum(i.token_estimate for i in memory_items)
        )
        return (
            conversation,
            retrieval_items,
            memory_items,
            CompressionResult(
                strategy="none",
                original_tokens=original,
                compressed_tokens=original,
            ),
        )


def _content_hash(item: ContextItem) -> str:
    return hashlib.md5(item.content.encode(), usedforsecurity=False).hexdigest()  # noqa: S324


class SimpleCompression:
    """Lossless dedup + oldest-first conversation truncation.

    Pass 1: Remove duplicate retrieval snippets (same content hash, keep first).
    Pass 2: Remove duplicate memory items (same memory_id or content hash).
    Pass 3: If still over budget, drop the oldest conversation items from the
            front of the list until the remainder fits.

    Every removed item is recorded in ``CompressionResult.removed_items``
    (as its ``source_id:content_hash`` fingerprint). Provenance of kept items
    is untouched.
    """

    def compress(
        self,
        conversation: tuple[ContextItem, ...],
        retrieval_items: tuple[ContextItem, ...],
        memory_items: tuple[ContextItem, ...],
        budget: TokenBudget,
    ) -> tuple[
        tuple[ContextItem, ...],
        tuple[ContextItem, ...],
        tuple[ContextItem, ...],
        CompressionResult,
    ]:
        original_tokens = (
            sum(i.token_estimate for i in conversation)
            + sum(i.token_estimate for i in retrieval_items)
            + sum(i.token_estimate for i in memory_items)
        )
        removed: list[str] = []

        # Pass 1: dedup retrieval by content hash
        seen_ret: set[str] = set()
        deduped_ret: list[ContextItem] = []
        for item in retrieval_items:
            h = _content_hash(item)
            if h in seen_ret:
                removed.append(f"retrieval:{h[:8]}")
            else:
                seen_ret.add(h)
                deduped_ret.append(item)

        # Pass 2: dedup memory by memory_id then content hash
        seen_mem: set[str] = set()
        deduped_mem: list[ContextItem] = []
        for item in memory_items:
            key = item.memory_id if item.memory_id else _content_hash(item)
            if key in seen_mem:
                removed.append(f"memory:{key[:8]}")
            else:
                seen_mem.add(key)
                deduped_mem.append(item)

        # Pass 3: truncate oldest conversation items until budget is met
        conv_list = list(conversation)
        ret_tokens = sum(i.token_estimate for i in deduped_ret)
        mem_tokens = sum(i.token_estimate for i in deduped_mem)
        available_for_conv = budget.conversation

        while conv_list and sum(i.token_estimate for i in conv_list) > available_for_conv:
            dropped = conv_list.pop(0)
            removed.append(f"conversation:{_content_hash(dropped)[:8]}")

        compressed_tokens = (
            sum(i.token_estimate for i in conv_list)
            + ret_tokens
            + mem_tokens
        )

        return (
            tuple(conv_list),
            tuple(deduped_ret),
            tuple(deduped_mem),
            CompressionResult(
                strategy="simple",
                original_tokens=original_tokens,
                compressed_tokens=compressed_tokens,
                removed_items=tuple(removed),
            ),
        )
