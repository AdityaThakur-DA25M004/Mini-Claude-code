"""Exceptions for the Planner Stack (Architecture V2.1, Phase 3)."""

from __future__ import annotations


class PlannerError(Exception):
    """Base class for all planner errors."""


class GoalNormalizationError(PlannerError):
    """Raised when a goal cannot be normalized from the input."""


class TaskDecompositionError(PlannerError):
    """Raised when a goal cannot be decomposed into tasks."""


class CyclicDependencyError(PlannerError):
    """Raised when task dependencies form a cycle."""

    def __init__(self, cycle: list[str]) -> None:
        self.cycle = cycle
        super().__init__(f"Cyclic dependency detected in tasks: {' -> '.join(cycle)}")


class ExecutionPlanError(PlannerError):
    """Raised when an execution plan is structurally invalid."""


class RecoveryError(PlannerError):
    """Raised when recovery planning fails unexpectedly."""


class VerificationError(PlannerError):
    """Raised when the verification gate encounters an unexpected state."""
