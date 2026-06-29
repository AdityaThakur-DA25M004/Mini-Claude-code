"""IncrementalScheduler: batch, coalesce, and prioritise incremental rebuild work.

Responsibilities
----------------
- Accept a :class:`~agent.repository.index.models.ChangeSet` and produce an
  ordered list of file paths that must be (re)parsed.
- Coalesce duplicate paths (e.g. rapid successive edits to the same file).
- Prioritise *active* files — the file set passed by the caller as recently
  opened — so they are rebuilt first.
- Exclude deleted paths (no reparsing needed, the rebuild step handles removal).

Design
------
- No background threads.  The scheduler is driven synchronously by IndexManager.
- ``schedule()`` is idempotent and pure: same inputs → same ordered output.
- ``batch_size`` limits how many files are processed per call (default unlimited).
"""

from __future__ import annotations

from agent.repository.index.exceptions import SchedulerError
from agent.repository.index.models import ChangeSet


class IncrementalScheduler:
    """Translates a ChangeSet into an ordered, de-duplicated work list."""

    def __init__(self, *, batch_size: int = 0) -> None:
        """
        Args:
            batch_size: Max files per schedule() call.  0 means unlimited.
        """
        if batch_size < 0:
            raise SchedulerError(f"batch_size must be >= 0, got {batch_size}")
        self._batch_size = batch_size

    # ── public API ─────────────────────────────────────────────────────────────

    def schedule(
        self,
        changeset: ChangeSet,
        *,
        active_files: list[str] | None = None,
    ) -> list[str]:
        """Return the ordered list of paths to (re)parse.

        Args:
            changeset:    Output of ``Manifest.diff()``.
            active_files: Recently accessed paths (prioritised).  Relative POSIX.

        Returns:
            De-duplicated list of relative POSIX paths, active files first, then
            the remainder in alphabetical order.
        """
        work_set: set[str] = set(changeset.affected_paths)

        prioritised: list[str] = []
        remainder:   list[str] = []

        active = set(active_files or [])
        for path in sorted(work_set):
            if path in active:
                prioritised.append(path)
            else:
                remainder.append(path)

        ordered = prioritised + remainder

        if self._batch_size > 0:
            ordered = ordered[: self._batch_size]

        return ordered

    def coalesce(self, paths: list[str]) -> list[str]:
        """Remove duplicates while preserving order."""
        seen: set[str] = set()
        result: list[str] = []
        for p in paths:
            if p not in seen:
                seen.add(p)
                result.append(p)
        return result
