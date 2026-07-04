"""Run Manager — durable lifecycle owner for runs (Architecture V2.1, Phase 1).

The RunManager owns a run's lifecycle (state machine, checkpoints, pause/resume,
cancellation, persistence) while LangGraph remains the execution engine. See
docs/architecture_review_v2_1.md and docs/implementation_specification_v2_1.md.
"""

from __future__ import annotations

from agent.run_manager.cancellation import CancellationToken, RunCancelledError
from agent.run_manager.execution import (
    CallableExecutionEngine,
    DefaultExecutionStrategy,
    ExecutionEngine,
    ExecutionStrategy,
    ToolAwareExecutionStrategy,
)
from agent.run_manager.manager import (
    RunManager,
    get_run_manager,
    reset_run_manager,
)
from agent.run_manager.models import BudgetState, Run, RunCheckpoint, RunState
from agent.run_manager.persistence import (
    InMemoryRunStore,
    RunNotFoundError,
    RunStore,
    SQLiteRunStore,
)
from agent.run_manager.state_machine import (
    ACTIVE_STATES,
    TERMINAL_STATES,
    TRANSITIONS,
    InvalidTransitionError,
    assert_transition,
    is_valid_transition,
)

__all__ = [
    "RunManager",
    "get_run_manager",
    "reset_run_manager",
    "Run",
    "RunState",
    "RunCheckpoint",
    "BudgetState",
    "RunStore",
    "InMemoryRunStore",
    "SQLiteRunStore",
    "RunNotFoundError",
    "TRANSITIONS",
    "ACTIVE_STATES",
    "TERMINAL_STATES",
    "InvalidTransitionError",
    "is_valid_transition",
    "assert_transition",
    "CancellationToken",
    "RunCancelledError",
    "ExecutionEngine",
    "ExecutionStrategy",
    "CallableExecutionEngine",
    "DefaultExecutionStrategy",
    "ToolAwareExecutionStrategy",
]
