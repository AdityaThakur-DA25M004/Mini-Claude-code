"""Immutable Pydantic v2 models for the Context Manager subsystem.

All models are frozen (immutable). Collection fields use ``tuple`` so equality
and hashing work correctly and no caller can mutate a bundle after assembly.
Incoming ``list`` values are coerced to ``tuple`` by field validators.
"""

from __future__ import annotations

import enum
import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ContextPurpose(str, enum.Enum):
    """Intended use of the assembled context.

    Each purpose maps to a distinct budget-allocation profile in
    :mod:`agent.context.budgeting`.
    """

    Planning = "Planning"
    Editing = "Editing"
    Review = "Review"
    Testing = "Testing"
    Chat = "Chat"
    Retrieval = "Retrieval"


class ContextSource(str, enum.Enum):
    """Where a ContextItem originated."""

    SystemPrompt = "SystemPrompt"
    Conversation = "Conversation"
    Retrieval = "Retrieval"
    Memory = "Memory"
    UserRequest = "UserRequest"


class ContextItem(BaseModel):
    """An atomic piece of context with full provenance metadata.

    Every item carries enough information for future diagnostics, replay,
    and UI timeline display.
    """

    model_config = ConfigDict(frozen=True)

    content: str
    source_type: ContextSource
    source_id: str = ""
    score: float = 1.0
    origin: str = ""
    timestamp: float = Field(default_factory=time.time)
    retrieval_query: str = ""
    memory_id: str = ""
    token_estimate: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class TokenBudget(BaseModel):
    """Immutable token allocation across context sections.

    ``total`` is the overall limit; the section fields are allocations within
    it. ``rebalance()`` in :mod:`agent.context.budgeting` redistributes
    unused headroom deterministically.
    """

    model_config = ConfigDict(frozen=True)

    total: int = 8192
    system_prompt: int = 1024
    conversation: int = 3072
    retrieval: int = 2048
    memory: int = 512
    user_request: int = 1024
    reserved_output: int = 512


class CompressionResult(BaseModel):
    """Record of what the compressor changed and why."""

    model_config = ConfigDict(frozen=True)

    strategy: str = "none"
    original_tokens: int = 0
    compressed_tokens: int = 0
    removed_items: tuple[str, ...] = ()

    @field_validator("removed_items", mode="before")
    @classmethod
    def _coerce_tuple(cls, v: Any) -> tuple:
        if isinstance(v, tuple):
            return v
        return tuple(v)


def _new_bundle_id() -> str:
    return "ctx_" + uuid.uuid4().hex


class ContextBundle(BaseModel):
    """Immutable, assembled context ready to pass to the execution engine.

    ``assembled_prompt`` is the final user-turn content that replaces the raw
    user message in the LangGraph state. All other fields support diagnostics,
    caching, resume, and the future Planner Stack.

    Collection fields (conversation, retrieval_items, memory_items, provenance)
    are ``tuple`` so the bundle is truly immutable and supports ``==`` equality.
    Incoming ``list`` values are coerced automatically.
    """

    model_config = ConfigDict(frozen=True)

    bundle_id: str = Field(default_factory=_new_bundle_id)
    run_id: str = ""
    purpose: ContextPurpose = ContextPurpose.Chat
    created_at: float = Field(default_factory=time.time)

    system_prompt: str = ""
    user_prompt: str = ""

    conversation: tuple[ContextItem, ...] = ()
    retrieval_items: tuple[ContextItem, ...] = ()
    memory_items: tuple[ContextItem, ...] = ()

    assembled_prompt: str = ""

    token_budget: TokenBudget = Field(default_factory=TokenBudget)
    compression: CompressionResult = Field(default_factory=CompressionResult)
    provenance: tuple[ContextItem, ...] = ()

    metadata: dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1

    @field_validator(
        "conversation", "retrieval_items", "memory_items", "provenance", mode="before"
    )
    @classmethod
    def _coerce_tuple(cls, v: Any) -> tuple:
        if isinstance(v, tuple):
            return v
        return tuple(v)
