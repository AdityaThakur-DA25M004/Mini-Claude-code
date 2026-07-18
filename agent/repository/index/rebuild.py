"""RebuildEngine: merge a new set of RepositoryFiles into an existing snapshot.

The engine produces a **new** immutable RepositorySnapshot from:
- The unchanged RepositoryFile objects carried over from the old snapshot.
- Freshly parsed RepositoryFile objects for changed paths.
- Removal of RepositoryFile objects whose paths were deleted.

No existing Phase 4A APIs are touched.  The output is a plain
RepositorySnapshot identical in type to what RepositoryManager.parse_repository()
produces — callers cannot tell the difference.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from agent.repository.models import RepositoryFile, RepositorySnapshot


class RebuildEngine:
    """Merges incremental parse results into a coherent new snapshot."""

    # ── public API ─────────────────────────────────────────────────────────────

    def merge(
        self,
        old_snapshot: RepositorySnapshot | None,
        reparsed_files: list[RepositoryFile],
        *,
        deleted_paths: list[str] | None = None,
        root_path: str = "",
        correlation_id: str = "",
    ) -> RepositorySnapshot:
        """Produce a new snapshot from the old one plus incremental updates.

        Args:
            old_snapshot:    Previous snapshot (may be None for first-time build).
            reparsed_files:  Freshly parsed RepositoryFile objects for changed paths.
            deleted_paths:   Relative POSIX paths that no longer exist.
            root_path:       Repository root (used when old_snapshot is None).
            correlation_id:  Propagated to the new snapshot.

        Returns:
            A new, frozen RepositorySnapshot combining carried-over and new files.
        """
        # Normalise all paths to POSIX for consistent cross-platform comparison
        deleted_set: set[str] = {self._normalise(p) for p in (deleted_paths or [])}
        reparsed_map: dict[str, RepositoryFile] = {
            self._normalise(rf.file_path): rf for rf in reparsed_files
        }

        kept: list[RepositoryFile] = []
        if old_snapshot is not None:
            for rf in old_snapshot.files:
                norm = self._normalise(rf.file_path)
                if norm in deleted_set or norm in reparsed_map:
                    continue
                kept.append(rf)

        final_files = kept + reparsed_files

        total_syms    = sum(len(rf.symbols)    for rf in final_files)
        total_imports = sum(len(rf.imports)    for rf in final_files)

        root = root_path or (old_snapshot.root_path if old_snapshot else "")

        return RepositorySnapshot(
            correlation_id=correlation_id,
            root_path=root,
            files=tuple(final_files),
            total_symbols=total_syms,
            total_imports=total_imports,
        )

    # ── internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _normalise(file_path: str) -> str:
        """Convert to POSIX-style relative path for consistent comparison.

        Backslashes are treated as separators on *every* platform, not just
        Windows: ``Path("sub\\a.py").as_posix()`` only collapses the backslash on
        Windows, so a snapshot written on Windows (``sub\\a.py``) would fail to
        match the same file parsed on Linux/CI (``sub/a.py``). Replacing
        backslashes first makes the key identical everywhere.
        """
        return PurePosixPath(str(file_path).replace("\\", "/")).as_posix()
