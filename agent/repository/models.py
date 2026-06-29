"""Immutable Pydantic v2 models for Repository Intelligence (Architecture V2.1, Phase 4A).

All models are frozen. Collection fields use ``tuple`` for immutability and
correct ``==`` equality. List inputs are coerced by field validators.
"""

from __future__ import annotations

import enum
import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ── ID factories ─────────────────────────────────────────────────────────────


def _new_sym_id() -> str:
    return "sym_" + uuid.uuid4().hex


def _new_ref_id() -> str:
    return "ref_" + uuid.uuid4().hex


def _new_edge_id() -> str:
    return "edge_" + uuid.uuid4().hex


def _new_file_id() -> str:
    return "file_" + uuid.uuid4().hex


def _new_snap_id() -> str:
    return "snap_" + uuid.uuid4().hex


def _new_report_id() -> str:
    return "rpt_" + uuid.uuid4().hex


def _new_map_id() -> str:
    return "map_" + uuid.uuid4().hex


def _new_node_id() -> str:
    return "node_" + uuid.uuid4().hex


def _new_metrics_id() -> str:
    return "met_" + uuid.uuid4().hex


# ── Enums ─────────────────────────────────────────────────────────────────────


class SymbolKind(str, enum.Enum):
    Module    = "Module"
    Class     = "Class"
    Function  = "Function"
    Method    = "Method"
    Variable  = "Variable"
    Import    = "Import"
    Decorator = "Decorator"
    Constant  = "Constant"


# ── Graph primitives ──────────────────────────────────────────────────────────


class GraphNode(BaseModel):
    """A vertex in any repository graph."""

    model_config = ConfigDict(frozen=True)

    node_id:        str = Field(default_factory=_new_node_id)
    label:          str
    kind:           SymbolKind
    file_path:      str = ""
    line:           int = 0
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1


class GraphEdge(BaseModel):
    """A directed edge in any repository graph."""

    model_config = ConfigDict(frozen=True)

    edge_id:        str = Field(default_factory=_new_edge_id)
    source_id:      str
    target_id:      str
    kind:           str   # "imports", "calls", "depends_on", "inherits", "references"
    weight:         float = 1.0
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1


# ── Core symbols ──────────────────────────────────────────────────────────────


class RepositorySymbol(BaseModel):
    """A named definition extracted from source code."""

    model_config = ConfigDict(frozen=True)

    symbol_id:      str = Field(default_factory=_new_sym_id)
    name:           str
    qualified_name: str                  # dotted: module.Class.method
    kind:           SymbolKind
    file_path:      str
    line:           int
    end_line:       int = 0
    docstring:      str = ""
    decorators:     tuple[str, ...] = ()
    is_public:      bool = True
    correlation_id: str = ""
    created_at:     float = Field(default_factory=time.time)
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1

    @field_validator("decorators", mode="before")
    @classmethod
    def _coerce_decorators(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v


class SymbolReference(BaseModel):
    """A usage of a symbol at a specific file location."""

    model_config = ConfigDict(frozen=True)

    ref_id:         str = Field(default_factory=_new_ref_id)
    symbol_id:      str
    file_path:      str
    line:           int
    context:        str = ""     # short surrounding code snippet
    correlation_id: str = ""
    created_at:     float = Field(default_factory=time.time)
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1


# ── Graph edges ───────────────────────────────────────────────────────────────


class ImportEdge(BaseModel):
    """A directed import relationship between two modules."""

    model_config = ConfigDict(frozen=True)

    edge_id:        str = Field(default_factory=_new_edge_id)
    source_module:  str
    target_module:  str
    alias:          str = ""
    is_from_import: bool = False
    names:          tuple[str, ...] = ()   # names from "from X import a, b"
    file_path:      str = ""
    line:           int = 0
    correlation_id: str = ""
    created_at:     float = Field(default_factory=time.time)
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1

    @field_validator("names", mode="before")
    @classmethod
    def _coerce_names(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v


class CallEdge(BaseModel):
    """An AST-approximate call relationship between two functions/methods."""

    model_config = ConfigDict(frozen=True)

    edge_id:               str = Field(default_factory=_new_edge_id)
    caller_qualified_name: str
    callee_name:           str
    file_path:             str = ""
    line:                  int = 0
    is_method_call:        bool = False
    correlation_id:        str = ""
    created_at:            float = Field(default_factory=time.time)
    metadata:              dict[str, Any] = Field(default_factory=dict)
    schema_version:        int = 1


class DependencyEdge(BaseModel):
    """A module-level dependency (derived from imports)."""

    model_config = ConfigDict(frozen=True)

    edge_id:         str = Field(default_factory=_new_edge_id)
    source_module:   str
    target_module:   str
    dependency_type: str = "import"    # "import", "test"
    correlation_id:  str = ""
    created_at:      float = Field(default_factory=time.time)
    metadata:        dict[str, Any] = Field(default_factory=dict)
    schema_version:  int = 1


# ── File and snapshot ─────────────────────────────────────────────────────────


class RepositoryFile(BaseModel):
    """Parsed representation of a single source file."""

    model_config = ConfigDict(frozen=True)

    file_id:     str = Field(default_factory=_new_file_id)
    file_path:   str
    module_name: str = ""
    symbols:     tuple[RepositorySymbol, ...] = ()
    imports:     tuple[ImportEdge, ...] = ()
    call_edges:  tuple[CallEdge, ...] = ()
    size_bytes:  int = 0
    line_count:  int = 0
    parse_error: str = ""      # non-empty when parsing failed
    parsed_at:   float = Field(default_factory=time.time)
    metadata:    dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1

    @field_validator("symbols", "imports", "call_edges", mode="before")
    @classmethod
    def _coerce_tuples(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v


class RepositorySnapshot(BaseModel):
    """Immutable parse result for an entire repository root."""

    model_config = ConfigDict(frozen=True)

    snapshot_id:    str = Field(default_factory=_new_snap_id)
    correlation_id: str = ""
    root_path:      str
    files:          tuple[RepositoryFile, ...] = ()
    total_symbols:  int = 0
    total_imports:  int = 0
    parsed_at:      float = Field(default_factory=time.time)
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1

    @field_validator("files", mode="before")
    @classmethod
    def _coerce_files(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v


# ── Analysis results ──────────────────────────────────────────────────────────


class ImpactReport(BaseModel):
    """Impact of modifying a symbol — callers, imports, risk."""

    model_config = ConfigDict(frozen=True)

    report_id:            str = Field(default_factory=_new_report_id)
    correlation_id:       str = ""
    symbol_id:            str
    symbol_name:          str
    affected_files:       tuple[str, ...] = ()
    direct_callers:       tuple[str, ...] = ()    # qualified names
    transitive_callers:   tuple[str, ...] = ()
    affected_imports:     tuple[str, ...] = ()    # module names
    estimated_risk:       float = 0.0             # 0.0–1.0
    is_public_api_change: bool = False
    created_at:           float = Field(default_factory=time.time)
    metadata:             dict[str, Any] = Field(default_factory=dict)
    schema_version:       int = 1

    @field_validator(
        "affected_files", "direct_callers", "transitive_callers", "affected_imports",
        mode="before",
    )
    @classmethod
    def _coerce_tuples(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v


class MapSection(BaseModel):
    """One named section of a RepositoryMap (e.g. 'agent', 'tests')."""

    model_config = ConfigDict(frozen=True)

    title:       str
    description: str = ""
    files:       tuple[str, ...] = ()
    metadata:    dict[str, Any] = Field(default_factory=dict)

    @field_validator("files", mode="before")
    @classmethod
    def _coerce_files(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v


class RepositoryMap(BaseModel):
    """Hierarchical summary of a repository for PlannerStack consumption."""

    model_config = ConfigDict(frozen=True)

    map_id:         str = Field(default_factory=_new_map_id)
    correlation_id: str = ""
    root_path:      str
    sections:       tuple[MapSection, ...] = ()
    total_files:    int = 0
    total_symbols:  int = 0
    generated_at:   float = Field(default_factory=time.time)
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1

    @field_validator("sections", mode="before")
    @classmethod
    def _coerce_sections(cls, v: Any) -> tuple:
        return tuple(v) if not isinstance(v, tuple) else v


class RepositoryMetrics(BaseModel):
    """Aggregate statistics from a repository parse cycle."""

    model_config = ConfigDict(frozen=True)

    total_files:       int = 0
    total_symbols:     int = 0
    total_imports:     int = 0
    total_calls:       int = 0
    parse_errors:      int = 0
    build_duration_ms: float = 0.0
    correlation_id:    str = ""
    created_at:        float = Field(default_factory=time.time)
    metadata:          dict[str, Any] = Field(default_factory=dict)
    schema_version:    int = 1
