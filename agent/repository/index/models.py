"""Immutable Pydantic v2 models for the Incremental Index Manager (Phase 4B).

All models are frozen.  Collection fields use ``tuple`` for immutability.
"""

from __future__ import annotations

import enum
import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ── ID factories ──────────────────────────────────────────────────────────────


def _new_fp_id() -> str:
    return "fp_" + uuid.uuid4().hex


def _new_cs_id() -> str:
    return "cs_" + uuid.uuid4().hex


def _new_im_id() -> str:
    return "im_" + uuid.uuid4().hex


# ── Change kinds ──────────────────────────────────────────────────────────────


class ChangeKind(str, enum.Enum):
    Added    = "Added"
    Modified = "Modified"
    Deleted  = "Deleted"
    Renamed  = "Renamed"
    Unchanged = "Unchanged"


# ── Core models ───────────────────────────────────────────────────────────────


class FileFingerprint(BaseModel):
    """Immutable per-file fingerprint used for change detection."""

    model_config = ConfigDict(frozen=True)

    fp_id:          str = Field(default_factory=_new_fp_id)
    file_path:      str                  # POSIX-normalised, relative to repo root
    content_hash:   str                  # hex SHA-256 of file contents
    mtime:          float = 0.0          # st_mtime at scan time
    size_bytes:     int   = 0            # st_size at scan time
    language:       str   = "python"
    parser_version: str   = "ast-stdlib"
    scanned_at:     float = Field(default_factory=time.time)
    schema_version: int   = 1


class FileChange(BaseModel):
    """One file's change record inside a ChangeSet."""

    model_config = ConfigDict(frozen=True)

    file_path:   str
    kind:        ChangeKind
    old_hash:    str = ""   # empty for Added
    new_hash:    str = ""   # empty for Deleted


class ChangeSet(BaseModel):
    """Output of Manifest.diff(): all files that changed since last scan."""

    model_config = ConfigDict(frozen=True)

    changeset_id:  str = Field(default_factory=_new_cs_id)
    root_path:     str
    changes:       tuple[FileChange, ...] = ()
    total_added:   int = 0
    total_modified: int = 0
    total_deleted: int = 0
    total_renamed: int = 0
    total_unchanged: int = 0
    scanned_at:    float = Field(default_factory=time.time)
    schema_version: int  = 1

    @field_validator("changes", mode="before")
    @classmethod
    def _coerce(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v

    @property
    def has_changes(self) -> bool:
        return (self.total_added + self.total_modified + self.total_deleted + self.total_renamed) > 0

    @property
    def affected_paths(self) -> list[str]:
        """Paths that need reparsing (added + modified + renamed new paths)."""
        return [
            c.file_path for c in self.changes
            if c.kind in {ChangeKind.Added, ChangeKind.Modified, ChangeKind.Renamed}
        ]

    @property
    def deleted_paths(self) -> list[str]:
        return [c.file_path for c in self.changes if c.kind is ChangeKind.Deleted]


class IndexMetrics(BaseModel):
    """Counters collected during one index update cycle."""

    model_config = ConfigDict(frozen=True)

    metrics_id:           str   = Field(default_factory=_new_im_id)
    files_scanned:        int   = 0
    files_indexed:        int   = 0
    files_skipped:        int   = 0
    cache_hits:           int   = 0
    cache_misses:         int   = 0
    full_rebuilds:        int   = 0
    incremental_rebuilds: int   = 0
    rebuild_duration_ms:  float = 0.0
    parse_duration_ms:    float = 0.0
    graph_update_duration_ms: float = 0.0
    ranking_update_duration_ms: float = 0.0
    correlation_id:       str   = ""
    created_at:           float = Field(default_factory=time.time)
    schema_version:       int   = 1
