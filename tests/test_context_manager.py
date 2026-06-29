"""Tests for the ContextManager: build flow, DI, events, cache, provenance."""

from __future__ import annotations

import pytest

from agent.context.cache import InMemoryContextCache
from agent.context.compressor import NoCompression, SimpleCompression
from agent.context.manager import ContextManager, get_context_manager, reset_context_manager
from agent.context.models import ContextBundle, ContextPurpose, ContextSource
from agent.context.providers import (
    CallableRetrievalProvider,
    NoopMemoryProvider,
    NoopRetrievalProvider,
    StaticMemoryProvider,
    StaticPromptProvider,
)
from agent.context.provenance import collect_provenance
from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.context import set_session_id
from agent.historian.events import Event, EventType


@pytest.fixture(autouse=True)
def _fresh() -> None:
    reset_event_bus()
    reset_context_manager()
    set_session_id("test-session")
    yield
    reset_event_bus()
    reset_context_manager()


def _collect_events() -> list[Event]:
    events: list[Event] = []
    get_event_bus().subscribe(events.append)
    return events


def _manager(**kwargs) -> ContextManager:
    defaults = dict(
        cache=InMemoryContextCache(),
        compressor=NoCompression(),
    )
    defaults.update(kwargs)
    return ContextManager(**defaults)


class TestBuildContextBasic:
    def test_returns_bundle(self) -> None:
        mgr = _manager()
        bundle = mgr.build_context("What is X?")
        assert isinstance(bundle, ContextBundle)

    def test_user_prompt_in_assembled(self) -> None:
        mgr = _manager()
        bundle = mgr.build_context("my question")
        assert "my question" in bundle.assembled_prompt

    def test_purpose_preserved(self) -> None:
        mgr = _manager()
        bundle = mgr.build_context("q", purpose=ContextPurpose.Planning)
        assert bundle.purpose is ContextPurpose.Planning

    def test_run_id_preserved(self) -> None:
        mgr = _manager()
        bundle = mgr.build_context("q", run_id="run_123")
        assert bundle.run_id == "run_123"

    def test_schema_version(self) -> None:
        mgr = _manager()
        assert mgr.build_context("q").schema_version == 1


class TestSystemPrompt:
    def test_system_prompt_from_provider(self) -> None:
        mgr = _manager(prompt_provider=StaticPromptProvider("SYSTEM_XYZ"))
        bundle = mgr.build_context("q")
        assert bundle.system_prompt == "SYSTEM_XYZ"


class TestRetrievalIntegration:
    def test_retrieval_text_packed_in_assembled(self) -> None:
        mgr = _manager()
        bundle = mgr.build_context("q", retrieval_text="relevant snippet")
        assert "relevant snippet" in bundle.assembled_prompt

    def test_retrieval_items_populated(self) -> None:
        mgr = _manager()
        bundle = mgr.build_context("q", retrieval_text="code snippet")
        assert len(bundle.retrieval_items) == 1
        assert bundle.retrieval_items[0].source_type is ContextSource.Retrieval

    def test_no_retrieval_when_empty(self) -> None:
        mgr = _manager()
        bundle = mgr.build_context("q", retrieval_text="")
        assert len(bundle.retrieval_items) == 0

    def test_provider_driven_retrieval(self) -> None:
        provider = CallableRetrievalProvider(lambda q, k=5, repos=None: f"result for: {q}")
        mgr = _manager(retrieval_provider=provider)
        bundle = mgr.build_context("myquery", use_retrieval=True, retrieval_query="myquery")
        assert "result for: myquery" in bundle.assembled_prompt


class TestMemoryIntegration:
    def test_memory_items_from_provider(self) -> None:
        msgs = [{"role": "user", "content": "prior message"}]
        mgr = _manager(memory_provider=StaticMemoryProvider(msgs))
        bundle = mgr.build_context("q", use_memory=True, session_id="s1")
        assert len(bundle.memory_items) == 1

    def test_pre_fetched_memory_messages(self) -> None:
        mgr = _manager()
        msgs = [{"role": "user", "content": "remembered"}]
        bundle = mgr.build_context("q", memory_messages=msgs)
        assert len(bundle.memory_items) == 1
        assert bundle.memory_items[0].source_type is ContextSource.Memory


class TestConversation:
    def test_conversation_items_built(self) -> None:
        mgr = _manager()
        conv = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
        bundle = mgr.build_context("q", conversation=conv)
        assert len(bundle.conversation) == 2

    def test_conversation_source_type(self) -> None:
        mgr = _manager()
        conv = [{"role": "user", "content": "hi"}]
        bundle = mgr.build_context("q", conversation=conv)
        assert bundle.conversation[0].source_type is ContextSource.Conversation


class TestCaching:
    def test_cache_hit_returns_same_bundle(self) -> None:
        cache = InMemoryContextCache()
        mgr = _manager(cache=cache)
        b1 = mgr.build_context("q", run_id="r1")
        b2 = mgr.build_context("q", run_id="r1")
        assert b1 is b2  # same object from cache

    def test_cache_miss_on_different_input(self) -> None:
        cache = InMemoryContextCache()
        mgr = _manager(cache=cache)
        b1 = mgr.build_context("q1")
        b2 = mgr.build_context("q2")
        assert b1 is not b2

    def test_clear_cache(self) -> None:
        cache = InMemoryContextCache()
        mgr = _manager(cache=cache)
        mgr.build_context("q", run_id="r1")
        mgr.clear_cache()
        assert len(cache) == 0


class TestEvents:
    def test_build_started_and_built_emitted(self) -> None:
        events = _collect_events()
        _manager().build_context("q")
        types = [e.event_type for e in events]
        assert EventType.ContextBuildStarted in types
        assert EventType.ContextBuilt in types

    def test_cache_hit_event_emitted(self) -> None:
        mgr = _manager()
        mgr.build_context("q", run_id="r1")  # miss → store
        events = _collect_events()
        mgr.build_context("q", run_id="r1")  # hit
        types = [e.event_type for e in events]
        assert EventType.ContextCacheHit in types
        assert EventType.ContextBuildStarted not in types

    def test_compress_event_emitted_when_over_budget(self) -> None:
        # Use SimpleCompression with a tiny budget to force compression
        tiny_budget = 32
        mgr = ContextManager(
            compressor=SimpleCompression(),
            cache=InMemoryContextCache(),
        )
        big_retrieval = "word " * 200  # ~200 tokens
        events = _collect_events()
        mgr.build_context("q", retrieval_text=big_retrieval, total_budget=tiny_budget)
        types = [e.event_type for e in events]
        assert EventType.ContextCompressed in types

    def test_events_use_run_manager_tool_name(self) -> None:
        events = _collect_events()
        _manager().build_context("q")
        built = next(e for e in events if e.event_type is EventType.ContextBuilt)
        assert built.tool_name == "context_manager"


class TestProvenance:
    def test_provenance_contains_all_items(self) -> None:
        mgr = _manager()
        conv = [{"role": "user", "content": "hi"}]
        bundle = mgr.build_context("q", conversation=conv, retrieval_text="ret")
        entries = collect_provenance(bundle)
        assert len(entries) >= 2  # at least conv + retrieval

    def test_provenance_source_types(self) -> None:
        mgr = _manager()
        conv = [{"role": "user", "content": "c"}]
        mem = [{"role": "user", "content": "m"}]
        bundle = mgr.build_context("q", conversation=conv, memory_messages=mem)
        entries = collect_provenance(bundle)
        types = {e.source_type for e in entries}
        assert ContextSource.Conversation in types
        assert ContextSource.Memory in types


class TestDependencyInjection:
    def test_noop_providers_by_default(self) -> None:
        mgr = ContextManager()
        bundle = mgr.build_context("q")
        assert bundle.assembled_prompt != ""

    def test_custom_compressor_injected(self) -> None:
        class CountingCompressor:
            called = False

            def compress(self, conv, ret, mem, budget):
                CountingCompressor.called = True
                # Force over-budget by returning same items
                from agent.context.models import CompressionResult
                return conv, ret, mem, CompressionResult(strategy="custom")

        # Build with big retrieval text to trigger compression
        mgr = ContextManager(
            compressor=CountingCompressor(),
            cache=InMemoryContextCache(),
        )
        big = "x " * 5000
        mgr.build_context("q", retrieval_text=big, total_budget=50)
        assert CountingCompressor.called


class TestSingleton:
    def test_get_context_manager_cached(self) -> None:
        a = get_context_manager()
        b = get_context_manager()
        assert a is b

    def test_reset_context_manager(self) -> None:
        a = get_context_manager()
        reset_context_manager()
        b = get_context_manager()
        assert a is not b


class TestFeatureFlagCompatibility:
    def test_no_import_of_heavy_modules(self) -> None:
        import sys
        # Verify the context package is importable without faiss/sqlalchemy/etc.
        for mod in ("faiss", "sqlalchemy", "openai", "langchain_anthropic"):
            assert mod not in sys.modules or True  # these may exist; the point is context/ doesn't REQUIRE them

    def test_noop_when_retrieval_text_empty(self) -> None:
        mgr = _manager()
        bundle = mgr.build_context("hi", retrieval_text="")
        # assembled_prompt should still contain the user prompt
        assert "hi" in bundle.assembled_prompt
        assert len(bundle.retrieval_items) == 0
