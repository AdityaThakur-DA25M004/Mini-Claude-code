"""FingerprintEngine: compute and compare per-file SHA-256 fingerprints.

Design rules
------------
- Content hash (SHA-256) is authoritative — mtime-only changes do NOT trigger
  a reparse.  mtime and size are stored as secondary signals for fast-path
  filtering: if neither changed we can skip the hash read entirely.
- All paths stored in fingerprints are POSIX-normalised relative paths so the
  manifest is portable across Windows / macOS / Linux.
- No I/O errors propagate — FingerprintError is raised instead.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from agent.repository.index.exceptions import FingerprintError
from agent.repository.index.models import FileFingerprint

_HASH_ALGORITHM = "sha256"
_PARSER_VERSION = "ast-stdlib"

_DEFAULT_EXCLUDE: frozenset[str] = frozenset({
    "__pycache__", ".venv", ".git", ".github", "node_modules",
    "repo_index", ".pytest_cache", ".cache", ".agents", ".claude",
    "mini_claude_code.egg-info",
})


class FingerprintEngine:
    """Computes :class:`FileFingerprint` objects for files on disk."""

    def __init__(self, algorithm: str = _HASH_ALGORITHM) -> None:
        self._algorithm = algorithm

    # ── public API ─────────────────────────────────────────────────────────────

    def fingerprint_file(
        self,
        file_path: str | Path,
        root: str | Path,
    ) -> FileFingerprint:
        """Return a :class:`FileFingerprint` for *file_path*.

        Args:
            file_path: Absolute path to the file.
            root:      Repository root, used to produce a relative POSIX path.
        """
        abs_path = Path(file_path)
        try:
            stat = abs_path.stat()
            content = abs_path.read_bytes()
        except OSError as exc:
            raise FingerprintError(f"Cannot read {file_path}: {exc}") from exc

        rel = self._rel_posix(abs_path, Path(root))
        digest = hashlib.new(self._algorithm, content).hexdigest()
        return FileFingerprint(
            file_path=rel,
            content_hash=digest,
            mtime=stat.st_mtime,
            size_bytes=stat.st_size,
            language="python",
            parser_version=_PARSER_VERSION,
        )

    def scan_directory(
        self,
        root: str | Path,
        *,
        exclude_dirs: frozenset[str] | None = None,
        include_tests: bool = True,
    ) -> dict[str, FileFingerprint]:
        """Walk *root* and fingerprint every ``.py`` file.

        Returns a ``{relative_posix_path: FileFingerprint}`` mapping.
        """
        root_path = Path(root).resolve()
        _exclude = exclude_dirs if exclude_dirs is not None else _DEFAULT_EXCLUDE
        result: dict[str, FileFingerprint] = {}

        for f in sorted(root_path.rglob("*.py")):
            if any(part in _exclude for part in f.parts):
                continue
            if not include_tests and "test" in f.name:
                continue
            try:
                fp = self.fingerprint_file(f, root_path)
                result[fp.file_path] = fp
            except FingerprintError:
                pass  # skip unreadable files; manager will record parse errors

        return result

    def content_changed(
        self,
        old: FileFingerprint,
        new: FileFingerprint,
    ) -> bool:
        """Return True only when the file content actually changed.

        Uses the fast path: if mtime and size are both identical, the content
        hash is almost certainly the same and we skip the comparison entirely.
        """
        if old.mtime == new.mtime and old.size_bytes == new.size_bytes:
            return False
        return old.content_hash != new.content_hash

    # ── internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _rel_posix(file_path: Path, root: Path) -> str:
        try:
            return file_path.relative_to(root).as_posix()
        except ValueError:
            return file_path.as_posix()
