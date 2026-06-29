"""IndexMetricsCollector: accumulates counters for one index update cycle.

All counters are additive; ``build()`` returns a frozen IndexMetrics snapshot.
"""

from __future__ import annotations

import time

from agent.repository.index.models import IndexMetrics


class IndexMetricsCollector:
    """Mutable accumulator that produces a frozen :class:`IndexMetrics`."""

    def __init__(self, correlation_id: str = "") -> None:
        self._corr_id                  = correlation_id
        self._files_scanned            = 0
        self._files_indexed            = 0
        self._files_skipped            = 0
        self._cache_hits               = 0
        self._cache_misses             = 0
        self._full_rebuilds            = 0
        self._incremental_rebuilds     = 0
        self._rebuild_duration_ms      = 0.0
        self._parse_duration_ms        = 0.0
        self._graph_update_ms          = 0.0
        self._ranking_update_ms        = 0.0
        self._start: float             = time.perf_counter()

    # ── increment helpers ─────────────────────────────────────────────────────

    def file_scanned(self)        -> None: self._files_scanned += 1
    def file_indexed(self)        -> None: self._files_indexed += 1
    def file_skipped(self)        -> None: self._files_skipped += 1
    def cache_hit(self)           -> None: self._cache_hits    += 1
    def cache_miss(self)          -> None: self._cache_misses  += 1
    def full_rebuild(self)        -> None: self._full_rebuilds += 1
    def incremental_rebuild(self) -> None: self._incremental_rebuilds += 1

    def add_parse_ms(self, ms: float)          -> None: self._parse_duration_ms     += ms
    def add_rebuild_ms(self, ms: float)        -> None: self._rebuild_duration_ms   += ms
    def add_graph_update_ms(self, ms: float)   -> None: self._graph_update_ms       += ms
    def add_ranking_update_ms(self, ms: float) -> None: self._ranking_update_ms     += ms

    # ── snapshot ──────────────────────────────────────────────────────────────

    def build(self) -> IndexMetrics:
        """Return an immutable :class:`IndexMetrics` snapshot."""
        return IndexMetrics(
            files_scanned=self._files_scanned,
            files_indexed=self._files_indexed,
            files_skipped=self._files_skipped,
            cache_hits=self._cache_hits,
            cache_misses=self._cache_misses,
            full_rebuilds=self._full_rebuilds,
            incremental_rebuilds=self._incremental_rebuilds,
            rebuild_duration_ms=round(self._rebuild_duration_ms, 3),
            parse_duration_ms=round(self._parse_duration_ms, 3),
            graph_update_duration_ms=round(self._graph_update_ms, 3),
            ranking_update_duration_ms=round(self._ranking_update_ms, 3),
            correlation_id=self._corr_id,
        )
