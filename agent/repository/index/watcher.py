"""FileWatcher abstraction for the Incremental Index Manager.

Provides:
- ``FileWatcher`` — ``@runtime_checkable`` Protocol (PlannerStack never knows
  which concrete implementation is in use).
- ``PollingFileWatcher`` — polls the filesystem on ``poll()`` rather than
  registering OS-level inotify/kqueue/FSEvents watchers.  No background
  thread; callers drive the poll explicitly.

Future implementations (not in Phase 4B):
- ``WatchdogFileWatcher`` — wraps the ``watchdog`` library.
- ``GitHookFileWatcher`` — reads changed paths from git post-commit/post-merge.
- ``LSPFileWatcher`` — receives file-change notifications from an LSP server.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from agent.repository.index.fingerprint import FingerprintEngine
from agent.repository.index.models import FileFingerprint

_DEFAULT_EXCLUDE: frozenset[str] = frozenset({
    "__pycache__", ".venv", ".git", ".github", "node_modules",
    "repo_index", ".pytest_cache", ".cache", ".agents", ".claude",
    "mini_claude_code.egg-info",
})


@runtime_checkable
class FileWatcher(Protocol):
    """Injectable filesystem-change source.

    ``poll()`` returns a ``{relative_posix_path: FileFingerprint}`` snapshot
    of all currently tracked files.  Callers compare this snapshot against the
    :class:`~agent.repository.index.manifest.RepositoryManifest` to detect
    changes.
    """

    def poll(
        self,
        root: str | Path,
        *,
        exclude_dirs: frozenset[str] | None = None,
        include_tests: bool = True,
    ) -> dict[str, FileFingerprint]: ...

    def root(self) -> str | Path: ...


class PollingFileWatcher:
    """Polls the filesystem for ``.py`` files on each ``poll()`` call.

    Stateless between calls — the fingerprinting / diff logic lives in the
    :class:`~agent.repository.index.manifest.RepositoryManifest`.  This watcher
    simply re-scans the directory tree and returns fresh fingerprints.
    """

    def __init__(
        self,
        root: str | Path,
        *,
        engine: FingerprintEngine | None = None,
        exclude_dirs: frozenset[str] | None = None,
    ) -> None:
        self._root    = Path(root).resolve()
        self._engine  = engine or FingerprintEngine()
        self._exclude = exclude_dirs or _DEFAULT_EXCLUDE

    def poll(
        self,
        root: str | Path | None = None,
        *,
        exclude_dirs: frozenset[str] | None = None,
        include_tests: bool = True,
    ) -> dict[str, FileFingerprint]:
        """Scan the directory and return ``{posix_rel_path: FileFingerprint}``."""
        scan_root   = Path(root).resolve() if root else self._root
        use_exclude = exclude_dirs if exclude_dirs is not None else self._exclude
        return self._engine.scan_directory(
            scan_root,
            exclude_dirs=use_exclude,
            include_tests=include_tests,
        )

    def root(self) -> Path:
        return self._root
