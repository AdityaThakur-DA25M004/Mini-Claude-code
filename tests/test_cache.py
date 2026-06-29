"""Tests for IndexCache: TTL, version, hit/miss, invalidation."""

from __future__ import annotations

import time

import pytest

from agent.repository.index.cache import IndexCache
from agent.repository.index.exceptions import CacheVersionError
from agent.repository.index.manifest import RepositoryManifest


def _manifest() -> RepositoryManifest:
    return RepositoryManifest()


class TestGet:
    def test_empty_cache_returns_none(self) -> None:
        cache = IndexCache()
        assert cache.get() is None

    def test_put_then_get_returns_manifest(self) -> None:
        cache = IndexCache()
        m = _manifest()
        cache.put(m)
        assert cache.get() is m

    def test_miss_increments_counter(self) -> None:
        cache = IndexCache()
        cache.get()
        assert cache.misses == 1

    def test_hit_increments_counter(self) -> None:
        cache = IndexCache()
        cache.put(_manifest())
        cache.get()
        assert cache.hits == 1


class TestTTL:
    def test_expired_entry_returns_none(self) -> None:
        cache = IndexCache(ttl_seconds=0.001)
        cache.put(_manifest())
        time.sleep(0.01)
        assert cache.get() is None

    def test_not_expired_returns_manifest(self) -> None:
        cache = IndexCache(ttl_seconds=60.0)
        m = _manifest()
        cache.put(m)
        assert cache.get() is m

    def test_zero_ttl_never_expires(self) -> None:
        cache = IndexCache(ttl_seconds=0.0)
        m = _manifest()
        cache.put(m)
        time.sleep(0.01)
        assert cache.get() is m


class TestVersion:
    def test_version_mismatch_raises(self) -> None:
        cache = IndexCache(cache_version=1)
        cache.put(_manifest())
        cache._stored_version = 99  # simulate stale version
        with pytest.raises(CacheVersionError):
            cache.get()

    def test_version_match_returns_manifest(self) -> None:
        cache = IndexCache(cache_version=1)
        m = _manifest()
        cache.put(m)
        assert cache.get() is m


class TestInvalidate:
    def test_invalidate_clears_manifest(self) -> None:
        cache = IndexCache()
        cache.put(_manifest())
        cache.invalidate()
        assert cache.get() is None

    def test_is_valid_false_after_invalidate(self) -> None:
        cache = IndexCache()
        cache.put(_manifest())
        cache.invalidate()
        assert not cache.is_valid

    def test_is_valid_true_when_fresh(self) -> None:
        cache = IndexCache()
        cache.put(_manifest())
        assert cache.is_valid
