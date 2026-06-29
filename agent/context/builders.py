"""Composable context builders.

Each builder converts raw input into one or more :class:`~agent.context.models.ContextItem`
objects. Builders are pure functions (or lightweight stateless objects) — they
never know about model providers, storage, or I/O.

Builders
--------
SystemPromptBuilder   — wraps a system-prompt string into a ContextItem
ConversationBuilder   — packs a message list into ContextItems (budget-aware)
RetrievalBuilder      — wraps a retrieval text blob into ContextItems
MemoryBuilder         — wraps loaded memory messages into ContextItems
AssemblyBuilder       — combines all items into a single ``assembled_prompt``
"""

from __future__ import annotations

from typing import Any

from agent.context.budgeting import estimate
from agent.context.models import ContextItem, ContextSource, TokenBudget


class SystemPromptBuilder:
    """Wraps a system-prompt string into a single :class:`ContextItem`."""

    def build(self, system_prompt: str) -> ContextItem:
        return ContextItem(
            content=system_prompt,
            source_type=ContextSource.SystemPrompt,
            source_id="system",
            token_estimate=estimate(system_prompt),
        )


class ConversationBuilder:
    """Packs a conversation message list into :class:`ContextItem` objects.

    When the total token estimate of all messages would exceed *budget*, the
    **oldest** messages (earliest in the list) are dropped first until the
    remainder fits. The ``user`` role is always preserved.
    """

    def build(
        self,
        messages: list[dict[str, Any]],
        budget: int | None = None,
    ) -> tuple[ContextItem, ...]:
        items = [
            ContextItem(
                content=str(m.get("content", "")),
                source_type=ContextSource.Conversation,
                source_id=m.get("role", ""),
                origin="conversation_history",
                token_estimate=estimate(str(m.get("content", ""))),
                metadata={"role": m.get("role", "")},
            )
            for m in messages
        ]

        if budget is None or budget <= 0:
            return tuple(items)

        # Trim oldest first until we fit.
        while items and sum(i.token_estimate for i in items) > budget:
            items.pop(0)

        return tuple(items)


class RetrievalBuilder:
    """Wraps a pre-fetched retrieval text blob into a :class:`ContextItem`."""

    def build(
        self,
        retrieval_text: str,
        query: str = "",
        source_id: str = "retrieval",
        score: float = 1.0,
    ) -> ContextItem | None:
        if not retrieval_text:
            return None
        return ContextItem(
            content=retrieval_text,
            source_type=ContextSource.Retrieval,
            source_id=source_id,
            score=score,
            retrieval_query=query,
            token_estimate=estimate(retrieval_text),
        )


class MemoryBuilder:
    """Converts loaded memory messages into :class:`ContextItem` objects."""

    def build(
        self,
        messages: list[dict[str, str]],
        budget: int | None = None,
    ) -> tuple[ContextItem, ...]:
        items = [
            ContextItem(
                content=str(m.get("content", "")),
                source_type=ContextSource.Memory,
                source_id=m.get("role", ""),
                memory_id=str(m.get("id", "")),
                origin="memory_store",
                token_estimate=estimate(str(m.get("content", ""))),
                metadata={"role": m.get("role", "")},
            )
            for m in messages
        ]

        if budget is None or budget <= 0:
            return tuple(items)

        while items and sum(i.token_estimate for i in items) > budget:
            items.pop(0)

        return tuple(items)


class AssemblyBuilder:
    """Combines context sections into a single ``assembled_prompt`` string.

    The assembled prompt replaces the raw user message in the LangGraph state.
    Only non-empty sections are included so the prompt stays clean.
    """

    def build(
        self,
        user_prompt: str,
        retrieval_items: tuple[ContextItem, ...] = (),
        memory_items: tuple[ContextItem, ...] = (),
        conversation_items: tuple[ContextItem, ...] = (),
    ) -> str:
        parts: list[str] = []

        if retrieval_items:
            retrieval_text = "\n\n".join(item.content for item in retrieval_items)
            parts.append(
                f"Use the following repository context to answer:\n\n{retrieval_text}"
            )

        if memory_items:
            mem_text = "\n".join(
                f"[{item.source_id}]: {item.content}" for item in memory_items
            )
            parts.append(f"Relevant memory:\n{mem_text}")

        parts.append(f"Question: {user_prompt}" if parts else user_prompt)

        return "\n\n---\n\n".join(parts)
