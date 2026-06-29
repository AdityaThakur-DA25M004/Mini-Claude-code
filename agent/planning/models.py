"""Immutable Pydantic v2 models for the Planner Stack (Architecture V2.1, Phase 3).

All models are frozen. Collection fields use ``tuple`` for true immutability and
correct ``==`` equality. Incoming ``list`` values are coerced by field validators.

context_purpose fields store the ContextPurpose *value string* (e.g. "Editing")
rather than the ContextPurpose enum to avoid a hard import dependency on
agent.context from the planning package.
"""

from __future__ import annotations

import enum
import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ── ID factories ─────────────────────────────────────────────────────────────


def _new_goal_id() -> str:
    return "goal_" + uuid.uuid4().hex


def _new_task_id() -> str:
    return "task_" + uuid.uuid4().hex


def _new_plan_id() -> str:
    return "plan_" + uuid.uuid4().hex


def _new_decision_id() -> str:
    return "dec_" + uuid.uuid4().hex


def _new_recovery_id() -> str:
    return "recovery_" + uuid.uuid4().hex


def _new_reflection_id() -> str:
    return "refl_" + uuid.uuid4().hex


# ── Enums ────────────────────────────────────────────────────────────────────


class TaskStatus(str, enum.Enum):
    Pending   = "Pending"
    Running   = "Running"
    Completed = "Completed"
    Failed    = "Failed"
    Skipped   = "Skipped"


class TaskType(str, enum.Enum):
    Locate   = "Locate"
    Read     = "Read"
    Edit     = "Edit"
    Test     = "Test"
    Review   = "Review"
    Verify   = "Verify"
    Generate = "Generate"
    Retrieve = "Retrieve"


class PlanStatus(str, enum.Enum):
    Draft      = "Draft"
    Ready      = "Ready"
    Executing  = "Executing"
    Completed  = "Completed"
    Failed     = "Failed"
    Recovering = "Recovering"


# ── Models ───────────────────────────────────────────────────────────────────


class Goal(BaseModel):
    """Normalized representation of user intent."""

    model_config = ConfigDict(frozen=True)

    goal_id:         str = Field(default_factory=_new_goal_id)
    correlation_id:  str = Field(default_factory=lambda: "corr_" + uuid.uuid4().hex)
    raw_input:       str
    normalized:      str
    intent:          str  # "rename", "fix", "generate", "test", "review", "refactor", "chat"
    context_purpose: str  # ContextPurpose value string — avoids cross-package import
    created_at:      float = Field(default_factory=time.time)
    metadata:        dict[str, Any] = Field(default_factory=dict)
    schema_version:  int = 1


class TaskDependency(BaseModel):
    """Explicit edge in the task dependency graph."""

    model_config = ConfigDict(frozen=True)

    task_id:        str
    depends_on:     str  # task_id this task depends on
    schema_version: int = 1


class Task(BaseModel):
    """An atomic unit of work within a plan."""

    model_config = ConfigDict(frozen=True)

    task_id:         str = Field(default_factory=_new_task_id)
    goal_id:         str
    correlation_id:  str
    task_type:       TaskType
    description:     str
    status:          TaskStatus = TaskStatus.Pending
    depends_on:      tuple[str, ...] = ()    # task_ids this task depends on
    tool_candidates: tuple[str, ...] = ()    # tool names that can execute this task
    estimated_tokens: int = 0
    context_purpose: str = "Chat"            # ContextPurpose value string
    risk_score:      float = 0.0             # 0.0 – 1.0
    created_at:      float = Field(default_factory=time.time)
    updated_at:      float = Field(default_factory=time.time)
    metadata:        dict[str, Any] = Field(default_factory=dict)
    schema_version:  int = 1

    @field_validator("depends_on", "tool_candidates", mode="before")
    @classmethod
    def _coerce_tuple(cls, v: Any) -> tuple:
        if isinstance(v, tuple):
            return v
        return tuple(v)


class TaskResult(BaseModel):
    """Outcome of executing a single Task."""

    model_config = ConfigDict(frozen=True)

    task_id:        str
    correlation_id: str
    status:         TaskStatus
    output:         str = ""
    error:          str = ""
    tokens_used:    int = 0
    elapsed_ms:     float = 0.0
    created_at:     float = Field(default_factory=time.time)
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1


class ExecutionPlan(BaseModel):
    """Immutable, ordered plan ready for the scheduler."""

    model_config = ConfigDict(frozen=True)

    plan_id:                str = Field(default_factory=_new_plan_id)
    goal_id:                str
    correlation_id:         str
    status:                 PlanStatus = PlanStatus.Draft
    tasks:                  tuple[Task, ...] = ()
    execution_order:        tuple[str, ...] = ()           # task_ids in scheduled order
    parallelizable:         tuple[tuple[str, ...], ...] = ()  # groups for future parallel exec
    estimated_total_tokens: int = 0
    estimated_cost_usd:     float = 0.0
    risk_score:             float = 0.0
    created_at:             float = Field(default_factory=time.time)
    metadata:               dict[str, Any] = Field(default_factory=dict)
    schema_version:         int = 1

    @field_validator("tasks", mode="before")
    @classmethod
    def _coerce_tasks(cls, v: Any) -> tuple:
        if isinstance(v, tuple):
            return v
        return tuple(v)

    @field_validator("execution_order", mode="before")
    @classmethod
    def _coerce_order(cls, v: Any) -> tuple:
        if isinstance(v, tuple):
            return v
        return tuple(v)

    @field_validator("parallelizable", mode="before")
    @classmethod
    def _coerce_parallel(cls, v: Any) -> tuple:
        if isinstance(v, tuple):
            return v
        return tuple(tuple(g) for g in v)


class PlannerDecision(BaseModel):
    """VerificationGate output — determines the next lifecycle action."""

    model_config = ConfigDict(frozen=True)

    decision_id:    str = Field(default_factory=_new_decision_id)
    correlation_id: str
    plan_id:        str
    decision:       str  # "continue", "retry", "abort", "escalate"
    reason:         str = ""
    created_at:     float = Field(default_factory=time.time)
    metadata:       dict[str, Any] = Field(default_factory=dict)
    schema_version: int = 1


class RecoveryPlan(BaseModel):
    """Fallback strategy when a task fails."""

    model_config = ConfigDict(frozen=True)

    recovery_id:       str = Field(default_factory=_new_recovery_id)
    goal_id:           str
    correlation_id:    str
    failed_task_id:    str
    strategy:          str  # "retry", "alternative", "rollback", "skip", "abort"
    alternative_tasks: tuple[Task, ...] = ()
    max_attempts:      int = 3
    created_at:        float = Field(default_factory=time.time)
    metadata:          dict[str, Any] = Field(default_factory=dict)
    schema_version:    int = 1

    @field_validator("alternative_tasks", mode="before")
    @classmethod
    def _coerce_tasks(cls, v: Any) -> tuple:
        if isinstance(v, tuple):
            return v
        return tuple(v)


class Reflection(BaseModel):
    """Deterministic post-execution reflection — no LLM calls."""

    model_config = ConfigDict(frozen=True)

    reflection_id:           str = Field(default_factory=_new_reflection_id)
    correlation_id:          str
    plan_id:                 str
    succeeded:               bool
    tasks_completed:         int = 0
    tasks_skipped:           int = 0
    tasks_failed:            int = 0
    should_revise_plan:      bool = False
    should_rerun_verification: bool = False
    summary:                 str = ""
    created_at:              float = Field(default_factory=time.time)
    metadata:                dict[str, Any] = Field(default_factory=dict)
    schema_version:          int = 1


class PlannerMetrics(BaseModel):
    """Timing and cost metrics for a completed planning cycle."""

    model_config = ConfigDict(frozen=True)

    plan_id:              str
    goal_id:              str
    correlation_id:       str
    planning_duration_ms: float = 0.0
    total_tasks:          int = 0
    estimated_tokens:     int = 0
    risk_score:           float = 0.0
    created_at:           float = Field(default_factory=time.time)
    metadata:             dict[str, Any] = Field(default_factory=dict)
    schema_version:       int = 1
