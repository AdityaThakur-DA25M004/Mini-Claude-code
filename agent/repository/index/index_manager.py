"""IndexManager: orchestrates the full incremental index pipeline.

Pipeline (ENABLE_INCREMENTAL_INDEXING=true)
-------------------------------------------
1. FileWatcher.poll(root)        → {rel_path: FileFingerprint}
2. Manifest.diff(fingerprints)   → ChangeSet
3. Scheduler.schedule(changeset) → ordered list of paths to reparse
4. PythonParser.parse_file(...)  → RepositoryFile per changed file
5. RebuildEngine.merge(...)      → new RepositorySnapshot
6. Manifest.apply_changeset(…)   → manifest updated
7. EventBus.publish(...)         → 8 new EventType entries

When the manifest is empty (first call), the entire tree is treated as
"Added" and the full scan acts as the initial population.  Subsequent calls
detect only the delta.

Singleton
---------
``get_index_manager()`` / ``reset_index_manager()`` mirror the existing
``get_repository_manager()`` / ``reset_repository_manager()`` singletons.

Performance
-----------
Target: <300ms for a single-file edit in a 50,000-file repository.
- FingerprintEngine fast-path skips hash computation when mtime+size unchanged.
- Scheduler limits work to changed files only.
- RebuildEngine carries over unchanged RepositoryFile objects by reference.
- No background threads; purely synchronous and call-site driven.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from agent.historian.bus import get_event_bus
from agent.historian.context import get_session_id
from agent.historian.events import Event, EventBus, EventType
from agent.repository.index.cache import IndexCache
from agent.repository.index.exceptions import RebuildError
from agent.repository.index.fingerprint import FingerprintEngine
from agent.repository.index.manifest import RepositoryManifest
from agent.repository.index.metrics import IndexMetricsCollector
from agent.repository.index.models import ChangeSet, IndexMetrics
from agent.repository.index.rebuild import RebuildEngine
from agent.repository.index.scheduler import IncrementalScheduler
from agent.repository.index.watcher import PollingFileWatcher
from agent.repository.models import RepositoryFile, RepositorySnapshot
from agent.repository.parser import PythonParser

_TOOL_NAME = "index_manager"

_DEFAULT_EXCLUDE: frozenset[str] = frozenset({
    "__pycache__", ".venv", ".git", ".github", "node_modules",
    "repo_index", ".pytest_cache", ".cache", ".agents", ".claude",
    "mini_claude_code.egg-info",
})


class IndexManager:
    """Orchestrates incremental repository scanning, fingerprinting, and rebuild.

    All dependencies are injectable for testability.
    """

    def __init__(
        self,
        *,
        parser: PythonParser | None = None,
        watcher: PollingFileWatcher | None = None,
        manifest: RepositoryManifest | None = None,
        scheduler: IncrementalScheduler | None = None,
        rebuild_engine: RebuildEngine | None = None,
        index_cache: IndexCache | None = None,
        fingerprint_engine: FingerprintEngine | None = None,
        event_bus: EventBus | None = None,
        session_id_provider: Callable[[], str] | None = None,
        exclude_dirs: frozenset[str] | None = None,
    ) -> None:
        self._parser    = parser or PythonParser()
        self._manifest  = manifest or RepositoryManifest()
        self._scheduler = scheduler or IncrementalScheduler()
        self._rebuild   = rebuild_engine or RebuildEngine()
        self._cache     = index_cache or IndexCache()
        self._fp_engine = fingerprint_engine or FingerprintEngine()
        self._bus       = event_bus or get_event_bus()
        self._sid       = session_id_provider or get_session_id
        self._exclude   = exclude_dirs or _DEFAULT_EXCLUDE
        # watcher is optional — if None we use FingerprintEngine.scan_directory directly
        self._watcher   = watcher

    # ── public API ─────────────────────────────────────────────────────────────

    def update(
        self,
        root: str | Path,
        old_snapshot: RepositorySnapshot | None = None,
        *,
        correlation_id: str = "",
        include_tests: bool = True,
        active_files: list[str] | None = None,
        force_full: bool = False,
    ) -> tuple[RepositorySnapshot, IndexMetrics]:
        """Run one incremental update cycle.

        Args:
            root:            Repository root directory.
            old_snapshot:    Previous snapshot from RepositoryManager cache.
            correlation_id:  Propagated to new snapshot and events.
            include_tests:   Whether to include test files.
            active_files:    Recently accessed paths (prioritised by scheduler).
            force_full:      When True, treat all files as changed (full rebuild).

        Returns:
            A ``(RepositorySnapshot, IndexMetrics)`` tuple.
        """
        root_path = Path(root).resolve()
        mtr = IndexMetricsCollector(correlation_id=correlation_id)
        t_total = time.perf_counter()

        # ── 1. Emit scan started ─────────────────────────────────────────────
        self._emit(
            EventType.RepositoryScanStarted,
            root=str(root_path),
            correlation_id=correlation_id,
        )

        # ── 2. Fingerprint the filesystem ────────────────────────────────────
        t_scan = time.perf_counter()
        if self._watcher is not None:
            new_fps = self._watcher.poll(
                root_path, exclude_dirs=self._exclude, include_tests=include_tests
            )
        else:
            new_fps = self._fp_engine.scan_directory(
                root_path, exclude_dirs=self._exclude, include_tests=include_tests
            )
        mtr_scan_ms = (time.perf_counter() - t_scan) * 1000
        for _ in new_fps:
            mtr.file_scanned()

        # ── 3. Compute changeset ─────────────────────────────────────────────
        if force_full or self._manifest.file_count == 0:
            changeset = self._manifest.diff(new_fps, str(root_path))
            mtr.full_rebuild()
        else:
            changeset = self._manifest.diff(new_fps, str(root_path))
            if changeset.has_changes:
                mtr.incremental_rebuild()
            else:
                mtr.file_skipped()

        self._emit(
            EventType.FilesChanged,
            root=str(root_path),
            added=changeset.total_added,
            modified=changeset.total_modified,
            deleted=changeset.total_deleted,
            renamed=changeset.total_renamed,
            unchanged=changeset.total_unchanged,
            correlation_id=correlation_id,
        )

        # ── 4. If nothing changed (and not forced), return old snapshot ──────
        if not force_full and not changeset.has_changes and old_snapshot is not None:
            mtr.cache_hit()
            self._emit(EventType.CacheHit, root=str(root_path), correlation_id=correlation_id)
            metrics = mtr.build()
            self._emit_completed(root_path, changeset, metrics, correlation_id)
            return old_snapshot, metrics

        mtr.cache_miss()
        self._emit(EventType.CacheMiss, root=str(root_path), correlation_id=correlation_id)

        # ── 5. Schedule rebuild ──────────────────────────────────────────────
        self._emit(
            EventType.IncrementalRebuildStarted,
            root=str(root_path),
            files_to_rebuild=len(changeset.affected_paths),
            correlation_id=correlation_id,
        )

        # When force_full=True, rebuild every file in the current scan
        if force_full:
            work_list = sorted(new_fps.keys())
        else:
            work_list = self._scheduler.schedule(changeset, active_files=active_files)

        # ── 6. Parse changed files ───────────────────────────────────────────
        t_parse = time.perf_counter()
        reparsed: list[RepositoryFile] = []
        for rel_path in work_list:
            abs_path = root_path / rel_path
            module   = self._to_module(abs_path, root_path)
            rf = self._parser.parse_file(
                str(abs_path),
                module_name=module,
                correlation_id=correlation_id,
            )
            reparsed.append(rf)
            mtr.file_indexed()
        mtr.add_parse_ms((time.perf_counter() - t_parse) * 1000)

        # ── 7. Merge into new snapshot ───────────────────────────────────────
        # Convert relative POSIX deleted paths to absolute so RebuildEngine can
        # match them against the absolute file_path stored in each RepositoryFile.
        abs_deleted = [str(root_path / rel) for rel in changeset.deleted_paths]
        t_rebuild = time.perf_counter()
        try:
            new_snapshot = self._rebuild.merge(
                old_snapshot,
                reparsed,
                deleted_paths=abs_deleted,
                root_path=str(root_path),
                correlation_id=correlation_id,
            )
        except Exception as exc:
            raise RebuildError(f"Snapshot merge failed: {exc}") from exc
        mtr.add_rebuild_ms((time.perf_counter() - t_rebuild) * 1000)

        # ── 8. Update manifest ───────────────────────────────────────────────
        self._manifest.apply_changeset(changeset, new_fps)
        self._cache.put(self._manifest)
        self._emit(
            EventType.ManifestUpdated,
            file_count=self._manifest.file_count,
            correlation_id=correlation_id,
        )

        # ── 9. Emit completion ───────────────────────────────────────────────
        metrics = mtr.build()
        self._emit_completed(root_path, changeset, metrics, correlation_id)

        return new_snapshot, metrics

    def get_manifest(self) -> RepositoryManifest:
        return self._manifest

    def clear_manifest(self) -> None:
        """Force a full rebuild on the next update() call."""
        self._manifest.clear()
        self._cache.invalidate()

    # ── internals ─────────────────────────────────────────────────────────────

    def _emit_completed(
        self,
        root_path: Path,
        changeset: ChangeSet,
        metrics: IndexMetrics,
        correlation_id: str,
    ) -> None:
        self._emit(
            EventType.IncrementalRebuildCompleted,
            root=str(root_path),
            files_rebuilt=metrics.files_indexed,
            files_skipped=metrics.files_skipped,
            parse_ms=metrics.parse_duration_ms,
            rebuild_ms=metrics.rebuild_duration_ms,
            correlation_id=correlation_id,
        )
        self._emit(
            EventType.RepositoryScanCompleted,
            root=str(root_path),
            total_files=self._manifest.file_count,
            correlation_id=correlation_id,
        )

    def _emit(self, event_type: EventType, **payload: Any) -> None:
        try:
            self._bus.publish(
                Event(
                    session_id=self._sid(),
                    tool_name=_TOOL_NAME,
                    event_type=event_type,
                    metadata=dict(payload),
                )
            )
        except Exception:
            pass

    @staticmethod
    def _to_module(file_path: Path, root: Path) -> str:
        try:
            rel = file_path.relative_to(root)
        except ValueError:
            return file_path.stem
        parts = list(rel.parts)
        if parts and parts[-1] == "__init__.py":
            parts = parts[:-1]
        elif parts and parts[-1].endswith(".py"):
            parts[-1] = parts[-1][:-3]
        return ".".join(parts) if parts else file_path.stem


# ── process-wide singleton ────────────────────────────────────────────────────

_index_manager: IndexManager | None = None


def get_index_manager(**kwargs: Any) -> IndexManager:
    """Return the process-wide IndexManager, creating it on first call."""
    global _index_manager
    if _index_manager is None:
        _index_manager = IndexManager(**kwargs)
    return _index_manager


def reset_index_manager() -> None:
    """Drop the global IndexManager (for tests)."""
    global _index_manager
    _index_manager = None
