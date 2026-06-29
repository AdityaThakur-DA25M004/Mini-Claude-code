"""Tests for the context bundle cache."""

from __future__ import annotations

import pytest

from agent.context.cache import InMemoryContextCache, build_cache_key
from agent.context.models import ContextBundle, ContextPurpose


def _bundle(bundle_id: str = "ctx_test") -> ContextBundle:
    return ContextBundle(bundle_id=bundle_id, assembled_prompt="hello")


def _key(**kwargs) -> str:
    defaults = dict(
        run_id="r1",
        purpose=ContextPurpose.Chat,
        conversation=[],
        retrieval_text="",
        memory_messages=[],
        system_prompt="sys",
        user_prompt="",
    )
    defaults.update(kwargs)
    return build_cache_key(**defaults)


class TestBuildCacheKey:
    def test_same_inputs_same_key(self) -> None:
        k1 = _key()
        k2 = _key()
        assert k1 == k2

    def test_different_run_id_different_key(self) -> None:
        assert _key(run_id="r1") != _key(run_id="r2")

    def test_different_purpose_different_key(self) -> None:
        assert _key(purpose=ContextPurpose.Chat) != _key(purpose=ContextPurpose.Planning)

    def test_different_conversation_different_key(self) -> None:
        k1 = _key(conversation=[{"role": "user", "content": "hi"}])
        k2 = _key(conversation=[{"role": "user", "content": "bye"}])
        assert k1 != k2

    def test_different_retrieval_text_different_key(self) -> None:
        assert _key(retrieval_text="a") != _key(retrieval_text="b")

    def test_different_memory_different_key(self) -> None:
        m1 = [{"role": "user", "content": "old message"}]
        assert _key(memory_messages=m1) != _key(memory_messages=[])

    def test_different_system_prompt_different_key(self) -> None:
        assert _key(system_prompt="v1") != _key(system_prompt="v2")

    def test_key_is_hex_string(self) -> None:
        k = _key()
        assert len(k) == 64  # SHA-256 hex
        assert all(c in "0123456789abcdef" for c in k)


class TestInMemoryContextCache:
    def test_miss_returns_none(self) -> None:
        cache = InMemoryContextCache()
        assert cache.get("nonexistent") is None

    def test_put_and_get(self) -> None:
        cache = InMemoryContextCache()
        bundle = _bundle()
        cache.put("k1", bundle)
        assert cache.get("k1") is bundle

    def test_invalidate_removes_entry(self) -> None:
        cache = InMemoryContextCache()
        cache.put("k1", _bundle())
        cache.invalidate("k1")
        assert cache.get("k1") is None

    def test_invalidate_nonexistent_is_noop(self) -> None:
        cache = InMemoryContextCache()
        cache.invalidate("ghost")  # should not raise

    def test_clear_removes_all(self) -> None:
        cache = InMemoryContextCache()
        for i in range(5):
            cache.put(f"k{i}", _bundle(f"ctx_{i}"))
        cache.clear()
        assert len(cache) == 0

    def test_len(self) -> None:
        cache = InMemoryContextCache()
        assert len(cache) == 0
        cache.put("a", _bundle("ctx_a"))
        cache.put("b", _bundle("ctx_b"))
        assert len(cache) == 2

    def test_overwrite_key(self) -> None:
        cache = InMemoryContextCache()
        b1 = _bundle("ctx_1")
        b2 = _bundle("ctx_2")
        cache.put("k", b1)
        cache.put("k", b2)
        assert cache.get("k") is b2
