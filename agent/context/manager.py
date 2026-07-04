"""ContextManager — the single owner of prompt assembly for V2.1 Phase 2.

No other subsystem may assemble prompts directly. The ContextManager:

- calls injected providers (retrieval, memory, conversation, prompt)
- budgets tokens deterministically
- builds ContextItems via composable builders
- compresses when sections exceed their allocation
- caches immutable bundles
- emits lifecycle events to the Historian EventBus

Dependencies are injected (Protocol-based) so the package is fully testable
without FAISS, SQLite, LangGraph, or Anthropic.

    Planner / UI ─► ContextManager ─► ContextBundle ─► ExecutionEngine ─► Model

Module-level singletons follow the pattern from agent/historian/instance.py and
agent/run_manager/manager.py.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent.context.budgeting import allocate, estimate
from agent.context.builders import (
    AssemblyBuilder,
    ConversationBuilder,
    MemoryBuilder,
    RetrievalBuilder,
    SystemPromptBuilder,
)
from agent.context.cache import ContextCache, InMemoryContextCache, build_cache_key
from agent.context.compressor import ContextCompressor, SimpleCompression
from agent.context.models import (
    ContextBundle,
    ContextItem,
    ContextPurpose,
    TokenBudget,
)
from agent.context.providers import (
    MemoryProvider,
    NoopMemoryProvider,
    NoopRetrievalProvider,
    RetrievalProvider,
    StaticPromptProvider,
)
from agent.historian.bus import get_event_bus
from agent.historian.context import get_session_id
from agent.historian.events import Event, EventBus, EventType

_TOOL_NAME = "context_manager"


class ContextManager:
    """Assembles model-ready context bundles via injected providers and builders.

    All heavy dependencies (retrieval, memory, compression, caching) are
    passed in at construction time — the class itself has no I/O imports.
    """

    def __init__(
        self,
        *,
        retrieval_provider: RetrievalProvider | None = None,
        memory_provider: MemoryProvider | None = None,
        prompt_provider: Any | None = None,
        compressor: ContextCompressor | None = None,
        cache: ContextCache | None = None,
        event_bus: EventBus | None = None,
        session_id_provider: Callable[[], str] | None = None,
        default_system_prompt: str = "",
        default_total_budget: int = 8192,
    ) -> None:
        self._retrieval = retrieval_provider or NoopRetrievalProvider()
        self._memory = memory_provider or NoopMemoryProvider()
        self._prompt_provider = prompt_provider or StaticPromptProvider(default_system_prompt)
        self._compressor: ContextCompressor = compressor or SimpleCompression()
        self._cache: ContextCache = cache or InMemoryContextCache()
        self._bus = event_bus or get_event_bus()
        self._session_id_provider = session_id_provider or get_session_id
        self._default_budget = default_total_budget

        # Stateless builders (no I/O)
        self._sys_builder = SystemPromptBuilder()
        self._conv_builder = ConversationBuilder()
        self._ret_builder = RetrievalBuilder()
        self._mem_builder = MemoryBuilder()
        self._asm_builder = AssemblyBuilder()

    # ── public API ───────────────────────────────────────────────────────────

    def build_context(
        self,
        user_prompt: str,
        *,
        purpose: ContextPurpose = ContextPurpose.Chat,
        run_id: str = "",
        session_id: str | None = None,
        # Pre-fetched inputs (caller has already done retrieval/memory IO)
        conversation: list[dict[str, Any]] | None = None,
        retrieval_text: str = "",
        retrieval_query: str = "",
        memory_messages: list[dict[str, str]] | None = None,
        # Provider-driven retrieval (ContextManager calls provider internally)
        use_retrieval: bool = False,
        retrieval_k: int = 5,
        retrieval_repos: list[str] | None = None,
        # Provider-driven memory (ContextManager loads from provider)
        use_memory: bool = False,
        memory_limit: int = 50,
        total_budget: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ContextBundle:
        """Assemble a :class:`ContextBundle` for the given user prompt and purpose.

        Supports two usage modes for retrieval and memory:
        * Pre-fetched: caller passes ``retrieval_text`` / ``memory_messages``.
        * Provider-driven: pass ``use_retrieval=True`` / ``use_memory=True`` and
          the manager calls the injected providers internally.

        Returns a cached bundle if inputs haven't changed since the last call.
        """
        sid = session_id or self._session_id_provider()
        budget_total = total_budget or self._default_budget

        # Resolve inputs (pre-fetched wins over provider)
        if not retrieval_text and use_retrieval:
            try:
                retrieval_text = self._retrieval.retrieve(
                    retrieval_query or user_prompt, k=retrieval_k, repos=retrieval_repos
                )
            except Exception:
                retrieval_text = ""

        conv = conversation or []
        mem_msgs: list[dict[str, str]] = []
        if memory_messages is not None:
            mem_msgs = memory_messages
        elif use_memory and sid:
            try:
                mem_msgs = self._memory.load(sid, limit=memory_limit)
            except Exception:
                mem_msgs = []

        system_prompt = self._prompt_provider.get_system_prompt()

        # Cache lookup
        cache_key = build_cache_key(
            run_id, purpose, conv, retrieval_text, mem_msgs, system_prompt, user_prompt
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._emit(sid, EventType.ContextCacheHit, run_id=run_id, purpose=purpose.value)
            return cached

        self._emit(sid, EventType.ContextBuildStarted, run_id=run_id, purpose=purpose.value)

        # Budget allocation
        budget: TokenBudget = allocate(budget_total, purpose)

        # Build items
        conv_items = self._conv_builder.build(conv, budget=budget.conversation)
        mem_items = self._mem_builder.build(mem_msgs, budget=budget.memory)
        ret_item = self._ret_builder.build(retrieval_text, query=retrieval_query or user_prompt)
        ret_items: tuple[ContextItem, ...] = (ret_item,) if ret_item is not None else ()

        # Compress if any section over budget
        conv_over = sum(i.token_estimate for i in conv_items) > budget.conversation
        ret_over = sum(i.token_estimate for i in ret_items) > budget.retrieval
        mem_over = sum(i.token_estimate for i in mem_items) > budget.memory

        if conv_over or ret_over or mem_over:
            conv_items, ret_items, mem_items, compression = self._compressor.compress(
                conv_items, ret_items, mem_items, budget
            )
            self._emit(
                sid,
                EventType.ContextCompressed,
                run_id=run_id,
                strategy=compression.strategy,
                original_tokens=compression.original_tokens,
                compressed_tokens=compression.compressed_tokens,
                removed_count=len(compression.removed_items),
            )
        else:
            from agent.context.models import CompressionResult
            total_est = (
                sum(i.token_estimate for i in conv_items)
                + sum(i.token_estimate for i in ret_items)
                + sum(i.token_estimate for i in mem_items)
            )
            compression = CompressionResult(
                strategy="none",
                original_tokens=total_est,
                compressed_tokens=total_est,
            )

        # Assemble prompt
        assembled = self._asm_builder.build(
            user_prompt,
            retrieval_items=ret_items,
            memory_items=mem_items,
            conversation_items=conv_items,
        )

        # Flat provenance: all non-system items
        all_items: tuple[ContextItem, ...] = conv_items + ret_items + mem_items

        bundle = ContextBundle(
            run_id=run_id,
            purpose=purpose,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            conversation=conv_items,
            retrieval_items=ret_items,
            memory_items=mem_items,
            assembled_prompt=assembled,
            token_budget=budget,
            compression=compression,
            provenance=all_items,
            metadata=metadata or {},
        )

        self._cache.put(cache_key, bundle)
        self._emit(
            sid,
            EventType.ContextBuilt,
            run_id=run_id,
            bundle_id=bundle.bundle_id,
            purpose=purpose.value,
            total_items=len(all_items),
            token_estimate=estimate(assembled),
        )
        return bundle

    def invalidate(self, cache_key: str) -> None:
        """Explicitly remove a bundle from the cache."""
        self._cache.invalidate(cache_key)

    def clear_cache(self) -> None:
        """Remove all cached bundles."""
        self._cache.clear()

    # ── internals ────────────────────────────────────────────────────────────

    def _emit(
        self,
        session_id: str,
        event_type: EventType,
        **payload: Any,
    ) -> None:
        try:
            self._bus.publish(
                Event(
                    session_id=session_id,
                    tool_name=_TOOL_NAME,
                    event_type=event_type,
                    metadata=dict(payload),
                )
            )
        except Exception:
            pass  # never let event emission crash context assembly


# ── process-wide singleton ────────────────────────────────────────────────────

_context_manager: ContextManager | None = None


def get_context_manager(
    retrieval_provider: RetrievalProvider | None = None,
    memory_provider: MemoryProvider | None = None,
    prompt_provider: Any | None = None,
    compressor: ContextCompressor | None = None,
    cache: ContextCache | None = None,
    default_system_prompt: str = "",
    default_total_budget: int = 8192,
) -> ContextManager:
    """Return the process-wide ContextManager, creating it on first call.

    All arguments are only used on *first* call (subsequent calls return the
    cached instance). Inject providers at startup; reset via
    :func:`reset_context_manager` between tests.
    """
    global _context_manager
    if _context_manager is None:
        _context_manager = ContextManager(
            retrieval_provider=retrieval_provider,
            memory_provider=memory_provider,
            prompt_provider=prompt_provider,
            compressor=compressor,
            cache=cache,
            default_system_prompt=default_system_prompt,
            default_total_budget=default_total_budget,
        )
    return _context_manager


def reset_context_manager() -> None:
    """Drop the global ContextManager (for tests)."""
    global _context_manager
    _context_manager = None
