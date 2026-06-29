"""Exception hierarchy for the Incremental Index Manager (Phase 4B)."""

from __future__ import annotations


class IndexError(Exception):
    """Base class for all incremental-index errors."""


class ManifestError(IndexError):
    """Raised on manifest read/write/diff failures."""


class FingerprintError(IndexError):
    """Raised when a file cannot be fingerprinted."""


class SchedulerError(IndexError):
    """Raised when the incremental scheduler cannot build a work plan."""


class RebuildError(IndexError):
    """Raised when the snapshot merge/rebuild step fails."""


class CacheVersionError(IndexError):
    """Raised when the index cache schema version is incompatible."""
