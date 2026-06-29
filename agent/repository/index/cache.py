"""IndexCache: in-memory manifest cache with TTL and schema versioning.

Responsibilities
----------------
- Store a ``RepositoryManifest`` for a given root path.
- Enforce a TTL (time-to-live) so stale manifests are evicted automatically.
- Track a ``cache_version`` so schema changes in FileFingerprint invalidate
  the cached manifest rather than silently serving incompatible data.
- Track hit / miss counters for metrics reporting.

The IndexCache is intentionally separate from InMemoryRepositoryCache so that
the two caches can be independently invalidated and tested.
"""

from __future__ import annotations

import time

from agent.repository.index.exceptions import CacheVersionError
from agent.repository.index.manifest import RepositoryManifest

_CURRENT_VERSION = 1


class IndexCache:
    """Per-root manifest cache with TTL and version enforcement."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 0.0,
        cache_version: int = _CURRENT_VERSION,
    ) -> None:
        """
        Args:
            ttl_seconds:   How long a cached manifest is valid.  0 = never expire.
            cache_version: Increment when FileFingerprint schema changes to force
                           cache invalidation.
        """
        self._ttl      = ttl_seconds
        self._version  = cache_version
        self._manifest: RepositoryManifest | None = None
        self._stored_at: float = 0.0
        self._stored_version: int = 0
        self.hits:   int = 0
        self.misses: int = 0

    # ── public API ─────────────────────────────────────────────────────────────

    def get(self) -> RepositoryManifest | None:
        """Return the cached manifest if valid, else None.

        Raises:
            CacheVersionError: If cached version != current version.
        """
        if self._manifest is None:
            self.misses += 1
            return None

        if self._stored_version != self._version:
            self._manifest = None
            self.misses += 1
            raise CacheVersionError(
                f"Cached manifest version {self._stored_version} != current {self._version}"
            )

        if self._ttl > 0 and (time.time() - self._stored_at) > self._ttl:
            self._manifest = None
            self.misses += 1
            return None

        self.hits += 1
        return self._manifest

    def put(self, manifest: RepositoryManifest) -> None:
        """Store *manifest* in the cache."""
        self._manifest       = manifest
        self._stored_at      = time.time()
        self._stored_version = self._version

    def invalidate(self) -> None:
        """Remove the cached manifest."""
        self._manifest  = None
        self._stored_at = 0.0

    @property
    def is_valid(self) -> bool:
        """True when a non-expired manifest is present."""
        if self._manifest is None:
            return False
        if self._stored_version != self._version:
            return False
        if self._ttl > 0 and (time.time() - self._stored_at) > self._ttl:
            return False
        return True
