"""Immutable domain models for the Run Manager.

These are the canonical, versioned, *frozen* Pydantic v2 models that describe a
run's lifecycle. Per docs/implementation_specification_v2_1.md, Run snapshots are
immutable: every state transition produces a *new* ``Run`` via ``with_state`` /
``model_copy`` rather than mutating an existing one.
"""

from __future__ import annotations

import enum
import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RunState(str, enum.Enum):
    """The twelve lifecycle states a run can occupy.

    Order matches docs/architecture_review_v2_1.md. Inherits from ``str`` so the
    value serializes cleanly to JSON / SQLite (mirrors EventType in the
    Historian).
    """

    Pending = "Pending"
    Planning = "Planning"
    Retrieving = "Retrieving"
    WaitingApproval = "WaitingApproval"
    Editing = "Editing"
    Testing = "Testing"
    Reviewing = "Reviewing"
    Verifying = "Verifying"
    Paused = "Paused"
    Completed = "Completed"
    Failed = "Failed"
    Cancelled = "Cancelled"


def _new_run_id() -> str:
    return "run_" + uuid.uuid4().hex


def _new_checkpoint_id() -> str:
    return "ckpt_" + uuid.uuid4().hex


class BudgetState(BaseModel):
    """Immutable budget counters for a run.

    Foundation only in Phase 1 — carried on the Run but not yet wired to model
    calls. Updates produce a new instance via ``model_copy``.
    """

    model_config = ConfigDict(frozen=True)

    token_used: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    retry_count: int = 0


class Run(BaseModel):
    """An immutable snapshot of a run at a point in its lifecycle.

    A run is never mutated in place. Transitions go through :meth:`with_state`,
    which returns a fresh, transition-stamped copy. The RunManager persists each
    new snapshot.
    """

    model_config = ConfigDict(frozen=True)

    run_id: str = Field(default_factory=_new_run_id)
    # Correlates every event/transition belonging to one user request/run flow
    # (per docs/implementation_specification_v2_1.md). Distinct from run_id so a
    # parent flow can later span multiple runs.
    correlation_id: str = Field(default_factory=lambda: "corr_" + uuid.uuid4().hex)
    session_id: str
    state: RunState = RunState.Pending
    goal: str = ""
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)

    parent_run_id: str | None = None
    checkpoint_id: str | None = None
    # When entering Paused, the active state we paused from (so resume can return
    # to it). None whenever the run is not paused.
    paused_from: RunState | None = None
    failure_reason: str | None = None
    budget: BudgetState = Field(default_factory=BudgetState)
    metadata: dict[str, Any] = Field(default_factory=dict)

    schema_version: int = 1

    def with_state(self, new_state: RunState, **changes: Any) -> "Run":
        """Return a new Run in ``new_state`` with ``updated_at`` refreshed.

        Entering ``Paused`` records the current state in ``paused_from`` (unless
        the caller overrides it). Leaving ``Paused`` clears ``paused_from``.
        Extra keyword arguments are applied as field overrides.
        """
        update: dict[str, Any] = {"state": new_state, "updated_at": time.time()}
        if new_state is RunState.Paused:
            update.setdefault("paused_from", self.state)
        elif self.state is RunState.Paused and "paused_from" not in changes:
            update["paused_from"] = None
        update.update(changes)
        return self.model_copy(update=update)


class RunCheckpoint(BaseModel):
    """An immutable, durable snapshot enabling pause/resume of a run.

    ``run_snapshot`` is the serialized :class:`Run` at checkpoint time.
    ``graph_state`` is the opaque LangGraph state dict — stored as-is in Phase 1
    so the execution engine can be resumed later without the Run Manager
    understanding its internals.

    To fully restore execution state, a checkpoint also references (Phase 1: as
    opaque dicts, owned by later subsystems):

        RunCheckpoint -> workspace_snapshot -> patch_queue -> context_bundle

    These are empty in Phase 1 but reserved so resume can reconstruct the
    complete execution state once the Workspace / Patch / Context subsystems
    land, without a checkpoint schema migration.
    """

    model_config = ConfigDict(frozen=True)

    checkpoint_id: str = Field(default_factory=_new_checkpoint_id)
    run_id: str
    state: RunState
    created_at: float = Field(default_factory=time.time)
    run_snapshot: dict[str, Any] = Field(default_factory=dict)
    graph_state: dict[str, Any] = Field(default_factory=dict)

    # Forward-compatible references to the rest of the execution state. Owned and
    # populated by later subsystems; opaque to the Run Manager in Phase 1.
    workspace_snapshot: dict[str, Any] = Field(default_factory=dict)
    patch_queue: dict[str, Any] = Field(default_factory=dict)
    context_bundle: dict[str, Any] = Field(default_factory=dict)

    schema_version: int = 1
