"""RepositoryManifest: tracks per-file fingerprints and computes change sets.

The manifest is the authoritative record of what was seen at the last scan.
It is purely in-memory (no disk persistence yet); each process start triggers
a full scan to populate it, after which incremental diffs are fast.

Design rules
------------
- Manifest stores ``{relative_posix_path → FileFingerprint}``.
- ``diff()`` compares a new fingerprint scan against the manifest and returns
  a :class:`~agent.repository.index.models.ChangeSet`.
- ``update()`` merges a new scan into the manifest and prunes deleted entries.
- Rename detection: a file that disappeared with the same hash as a new file
  is classified as ``Renamed`` rather than ``Deleted + Added``.
"""

from __future__ import annotations

import time

from agent.repository.index.models import (
    ChangeKind,
    ChangeSet,
    FileChange,
    FileFingerprint,
)


class RepositoryManifest:
    """In-memory per-file fingerprint store."""

    def __init__(self) -> None:
        # relative POSIX path → FileFingerprint
        self._entries: dict[str, FileFingerprint] = {}
        self._last_updated: float = 0.0

    # ── public API ─────────────────────────────────────────────────────────────

    @property
    def file_count(self) -> int:
        return len(self._entries)

    @property
    def last_scan(self) -> float:
        return self._last_updated

    @property
    def indexed_files(self) -> list[str]:
        return list(self._entries.keys())

    def get(self, rel_path: str) -> FileFingerprint | None:
        return self._entries.get(rel_path)

    def diff(
        self,
        new_fingerprints: dict[str, FileFingerprint],
        root_path: str = "",
    ) -> ChangeSet:
        """Compare *new_fingerprints* against the manifest and return a ChangeSet.

        Rename detection: if a path disappeared and another new path has the
        same content hash, they are paired as a ``Renamed`` change.
        """
        old_keys = set(self._entries.keys())
        new_keys = set(new_fingerprints.keys())

        # Unchanged: same path, same hash (fast-path via mtime+size first)
        unchanged_keys: set[str] = set()
        for path in old_keys & new_keys:
            old_fp = self._entries[path]
            new_fp = new_fingerprints[path]
            if not _content_changed(old_fp, new_fp):
                unchanged_keys.add(path)

        actually_modified = (old_keys & new_keys) - unchanged_keys
        raw_deleted = old_keys - new_keys
        raw_added   = new_keys - old_keys

        # Rename detection: match deleted hashes to added hashes
        hash_to_deleted: dict[str, str] = {
            self._entries[p].content_hash: p for p in raw_deleted
        }
        hash_to_added: dict[str, str] = {
            new_fingerprints[p].content_hash: p for p in raw_added
        }

        renames: list[tuple[str, str]] = []  # (old_path, new_path)
        for h, old_p in hash_to_deleted.items():
            if h in hash_to_added:
                renames.append((old_p, hash_to_added[h]))

        renamed_old = {r[0] for r in renames}
        renamed_new = {r[1] for r in renames}
        true_deleted = raw_deleted - renamed_old
        true_added   = raw_added   - renamed_new

        changes: list[FileChange] = []

        for path in sorted(true_added):
            changes.append(FileChange(
                file_path=path,
                kind=ChangeKind.Added,
                new_hash=new_fingerprints[path].content_hash,
            ))

        for old_p, new_p in sorted(renames):
            changes.append(FileChange(
                file_path=new_p,
                kind=ChangeKind.Renamed,
                old_hash=self._entries[old_p].content_hash,
                new_hash=new_fingerprints[new_p].content_hash,
            ))

        for path in sorted(actually_modified):
            changes.append(FileChange(
                file_path=path,
                kind=ChangeKind.Modified,
                old_hash=self._entries[path].content_hash,
                new_hash=new_fingerprints[path].content_hash,
            ))

        for path in sorted(true_deleted):
            changes.append(FileChange(
                file_path=path,
                kind=ChangeKind.Deleted,
                old_hash=self._entries[path].content_hash,
            ))

        for path in sorted(unchanged_keys):
            changes.append(FileChange(
                file_path=path,
                kind=ChangeKind.Unchanged,
                old_hash=self._entries[path].content_hash,
                new_hash=new_fingerprints[path].content_hash,
            ))

        return ChangeSet(
            root_path=root_path,
            changes=tuple(changes),
            total_added=len(true_added),
            total_modified=len(actually_modified),
            total_deleted=len(true_deleted),
            total_renamed=len(renames),
            total_unchanged=len(unchanged_keys),
        )

    def update(self, new_fingerprints: dict[str, FileFingerprint]) -> None:
        """Replace the manifest with *new_fingerprints*, pruning deleted files."""
        self._entries = dict(new_fingerprints)
        self._last_updated = time.time()

    def apply_changeset(
        self,
        changeset: ChangeSet,
        new_fingerprints: dict[str, FileFingerprint],
    ) -> None:
        """Incrementally update manifest entries from a changeset.

        More efficient than a full ``update()`` when most files are unchanged.
        """
        for change in changeset.changes:
            if change.kind is ChangeKind.Deleted:
                self._entries.pop(change.file_path, None)
            elif change.kind in {
                ChangeKind.Added,
                ChangeKind.Modified,
                ChangeKind.Renamed,
            }:
                fp = new_fingerprints.get(change.file_path)
                if fp is not None:
                    self._entries[change.file_path] = fp
            # Unchanged: no-op
        self._last_updated = time.time()

    def clear(self) -> None:
        """Reset the manifest (forces a full rebuild on next scan)."""
        self._entries.clear()
        self._last_updated = 0.0


# ── helpers ───────────────────────────────────────────────────────────────────


def _content_changed(old: FileFingerprint, new: FileFingerprint) -> bool:
    if old.mtime == new.mtime and old.size_bytes == new.size_bytes:
        return False
    return old.content_hash != new.content_hash
