"""Immutable Pydantic v2 models for the Tool Orchestrator (Architecture V2.1, Phase 5).

All models are frozen. Every model includes schema_version, timestamps,
and correlation_id per the V2.1 spec.
"""

from __future__ import annotations

import enum
import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agent.tools.capabilities import ToolCapabilityKind


# ── ID factories ──────────────────────────────────────────────────────────────

def _uid(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:12]


# ── Enums ─────────────────────────────────────────────────────────────────────

class ToolPriority(str, enum.Enum):
    Critical   = "Critical"
    High       = "High"
    Normal     = "Normal"
    Low        = "Low"
    Background = "Background"


class ExecutionMode(str, enum.Enum):
    Sequential = "Sequential"
    Parallel   = "Parallel"   # reserved for future parallel execution
    Batch      = "Batch"      # reserved for future batch execution


class RecoveryAction(str, enum.Enum):
    Retry       = "Retry"
    Alternative = "Alternative"
    Rollback    = "Rollback"   # reserved for future workspace rollback
    Escalate    = "Escalate"


# ── Core domain models ────────────────────────────────────────────────────────

class ToolCapability(BaseModel):
    """Describes a single capability offered by a tool."""

    model_config = ConfigDict(frozen=True)

    capability_id:  str = Field(default_factory=lambda: _uid("cap_"))
    kind:           ToolCapabilityKind
    description:    str = ""
    schema_version: int = 1


class Tool(BaseModel):
    """Immutable descriptor for a registered tool.

    ``callable`` is NOT stored here — it lives in the registry alongside this
    descriptor. Models must be serialisable; callables are not.
    """

    model_config = ConfigDict(frozen=True)

    tool_id:        str = Field(default_factory=lambda: _uid("tool_"))
    name:           str
    description:    str = ""
    version:        str = "1.0.0"
    capabilities:   tuple[ToolCapabilityKind, ...] = ()
    priority:       ToolPriority = ToolPriority.Normal
    created_at:     float = Field(default_factory=time.time)
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1


class CapabilityRequirement(BaseModel):
    """Structured request for tools with specific capabilities.

    Used by the CapabilityResolver when the caller needs *what* a tool can do
    (not a specific tool name).
    """

    model_config = ConfigDict(frozen=True)

    requirement_id:        str = Field(default_factory=lambda: _uid("req_"))
    required_capabilities: tuple[ToolCapabilityKind, ...] = ()
    preferred_tool:        str | None = None
    priority:              ToolPriority = ToolPriority.Normal
    correlation_id:        str = ""
    created_at:            float = Field(default_factory=time.time)
    schema_version:        int = 1


class ToolInvocation(BaseModel):
    """Immutable request to invoke a tool."""

    model_config = ConfigDict(frozen=True)

    invocation_id:  str = Field(default_factory=lambda: _uid("inv_"))
    tool_name:      str
    args:           dict[str, Any] = Field(default_factory=dict)
    correlation_id: str = ""
    run_id:         str | None = None
    task_id:        str | None = None
    started_at:     float = Field(default_factory=time.time)
    schema_version: int = 1


class ToolSelection(BaseModel):
    """Record of which tool was selected and why."""

    model_config = ConfigDict(frozen=True)

    selection_id:          str = Field(default_factory=lambda: _uid("sel_"))
    invocation_id:         str
    tool_name:             str
    reason:                str = ""
    candidates_considered: int = 0
    selection_duration_ms: float = 0.0
    created_at:            float = Field(default_factory=time.time)
    schema_version:        int = 1


class ToolExecution(BaseModel):
    """Snapshot of an in-flight execution (created when executor starts)."""

    model_config = ConfigDict(frozen=True)

    execution_id:   str = Field(default_factory=lambda: _uid("exec_"))
    invocation_id:  str
    tool_name:      str
    started_at:     float = Field(default_factory=time.time)
    schema_version: int = 1


class ToolExecutionResult(BaseModel):
    """Outcome of a completed tool execution."""

    model_config = ConfigDict(frozen=True)

    result_id:      str = Field(default_factory=lambda: _uid("res_"))
    execution_id:   str = ""
    invocation_id:  str
    tool_name:      str
    output:         str = ""
    success:        bool = True
    duration_ms:    float = 0.0
    policy_checked: bool = False
    created_at:     float = Field(default_factory=time.time)
    schema_version: int = 1


class ToolFailure(BaseModel):
    """Structured record of a tool execution failure."""

    model_config = ConfigDict(frozen=True)

    failure_id:     str = Field(default_factory=lambda: _uid("fail_"))
    invocation_id:  str
    tool_name:      str
    error:          str
    # "exception" | "timeout" | "not_found" | "policy_violation"
    error_type:     str = "exception"
    retryable:      bool = False
    created_at:     float = Field(default_factory=time.time)
    schema_version: int = 1


class RecoveryStrategy(BaseModel):
    """Output of the RecoveryHandler — prescribes the next action after failure."""

    model_config = ConfigDict(frozen=True)

    strategy_id:      str = Field(default_factory=lambda: _uid("strat_"))
    failure_id:       str
    action:           RecoveryAction
    alternative_tool: str | None = None   # populated when action == Alternative
    max_attempts:     int = 1
    reason:           str = ""
    created_at:       float = Field(default_factory=time.time)
    schema_version:   int = 1


class ToolMetrics(BaseModel):
    """Frozen snapshot of accumulated metrics for one tool."""

    model_config = ConfigDict(frozen=True)

    tool_name:         str
    invocation_count:  int = 0
    failure_count:     int = 0
    retry_count:       int = 0
    fallback_count:    int = 0
    selection_count:   int = 0
    total_duration_ms: float = 0.0
    avg_duration_ms:   float = 0.0
    created_at:        float = Field(default_factory=time.time)
    schema_version:    int = 1
