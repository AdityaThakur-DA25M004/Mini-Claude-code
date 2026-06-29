"""Protocol interfaces for Incremental Index Manager dependency injection.

All protocols are ``@runtime_checkable`` for test-time isinstance() checks.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ManifestStore(Protocol):
    """Stores and retrieves a RepositoryManifest."""

    @property
    def file_count(self) -> int: ...

    def get(self, rel_path: str) -> Any: ...

    def diff(self, new_fingerprints: dict, root_path: str) -> Any: ...

    def update(self, new_fingerprints: dict) -> None: ...

    def apply_changeset(self, changeset: Any, new_fingerprints: dict) -> None: ...

    def clear(self) -> None: ...


@runtime_checkable
class FingerprintProvider(Protocol):
    """Computes file fingerprints."""

    def fingerprint_file(self, file_path: Any, root: Any) -> Any: ...

    def scan_directory(
        self,
        root: Any,
        *,
        exclude_dirs: Any,
        include_tests: bool,
    ) -> dict: ...

    def content_changed(self, old: Any, new: Any) -> bool: ...


@runtime_checkable
class WatcherProvider(Protocol):
    """Polls the filesystem for current file fingerprints."""

    def poll(
        self,
        root: Any,
        *,
        exclude_dirs: Any,
        include_tests: bool,
    ) -> dict: ...

    def root(self) -> Any: ...


@runtime_checkable
class SchedulerProvider(Protocol):
    """Orders the work list for incremental rebuilds."""

    def schedule(
        self,
        changeset: Any,
        *,
        active_files: list | None,
    ) -> list: ...

    def coalesce(self, paths: list) -> list: ...


@runtime_checkable
class RepositoryCacheProvider(Protocol):
    """Provides access to the IndexCache."""

    def get(self) -> Any: ...

    def put(self, manifest: Any) -> None: ...

    def invalidate(self) -> None: ...

    @property
    def is_valid(self) -> bool: ...
