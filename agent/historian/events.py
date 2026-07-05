"""Typed Event model and EventBus for the Development Historian."""

from __future__ import annotations

import enum
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field


class EventType(str, enum.Enum):
    """All event types the Historian can record (per docs/historian.md)."""

    RepositorySearch = "RepositorySearch"
    FileRead = "FileRead"
    FileWrite = "FileWrite"
    PatchApplied = "PatchApplied"
    TestRun = "TestRun"
    ReviewRun = "ReviewRun"
    Error = "Error"
    Retry = "Retry"
    SummaryCreated = "SummaryCreated"
    ArchitectureDecision = "ArchitectureDecision"

    # Run lifecycle events emitted by the Run Manager (Architecture V2.1, Phase 1).
    RunCreated = "RunCreated"
    RunStateChanged = "RunStateChanged"
    RunCheckpointed = "RunCheckpointed"
    RunResumed = "RunResumed"
    RunPaused = "RunPaused"
    RunCancelled = "RunCancelled"
    RunCompleted = "RunCompleted"
    RunFailed = "RunFailed"

    # Context Manager events emitted by ContextManager (Architecture V2.1, Phase 2).
    ContextBuildStarted = "ContextBuildStarted"
    ContextBuilt = "ContextBuilt"
    ContextCompressed = "ContextCompressed"
    ContextCacheHit = "ContextCacheHit"
    ContextCacheMiss = "ContextCacheMiss"

    # Planner Stack events emitted by PlannerStack (Architecture V2.1, Phase 3).
    PlanningStarted = "PlanningStarted"
    GoalCreated = "GoalCreated"
    TasksDecomposed = "TasksDecomposed"
    ExecutionPlanCreated = "ExecutionPlanCreated"
    RecoveryPlanCreated = "RecoveryPlanCreated"
    ReflectionCompleted = "ReflectionCompleted"
    VerificationGateEvaluated = "VerificationGateEvaluated"

    # Repository Intelligence events (Architecture V2.1, Phase 4A).
    RepositoryParsed = "RepositoryParsed"
    RepositoryMapped = "RepositoryMapped"
    SymbolIndexed = "SymbolIndexed"
    ImpactAnalyzed = "ImpactAnalyzed"
    RepositoryRanked = "RepositoryRanked"

    # Incremental Index Manager events (Architecture V2.1, Phase 4B).
    RepositoryScanStarted = "RepositoryScanStarted"
    RepositoryScanCompleted = "RepositoryScanCompleted"
    FilesChanged = "FilesChanged"
    IncrementalRebuildStarted = "IncrementalRebuildStarted"
    IncrementalRebuildCompleted = "IncrementalRebuildCompleted"
    CacheHit = "CacheHit"
    CacheMiss = "CacheMiss"
    ManifestUpdated = "ManifestUpdated"

    # Reasoning loop events (Iterative Agent Loop evolution).
    # One IterationCompleted event carries the full per-iteration reasoning
    # snapshot (observation summary, planner updates, confidence change,
    # evidence additions, tool usefulness, stopping rationale) — Goal 10.
    IterationCompleted = "IterationCompleted"

    # Review Agent event: one ReviewAgentCompleted per pre-completion review,
    # carrying finding counts by severity, the decision, duration, confidence
    # change, and the verification summary.
    ReviewAgentCompleted = "ReviewAgentCompleted"

    # Verification Pipeline event: one VerificationPipelineCompleted per staged
    # verification pass, carrying per-stage status/confidence, the aggregate
    # decision, finding counts, duration, and confidence change.
    VerificationPipelineCompleted = "VerificationPipelineCompleted"

    # Benchmark Framework events: emitted while comparing execution modes
    # (baseline / reasoning loop / repository advisor / review agent / full
    # pipeline). BenchmarkModeCompleted carries one mode-run's metrics;
    # BenchmarkCompleted carries the suite-level aggregate.
    BenchmarkStarted = "BenchmarkStarted"
    BenchmarkModeCompleted = "BenchmarkModeCompleted"
    BenchmarkCompleted = "BenchmarkCompleted"

    # Tool Orchestrator events (Architecture V2.1, Phase 5).
    ToolRegistered = "ToolRegistered"
    ToolSelected = "ToolSelected"
    ToolExecutionStarted = "ToolExecutionStarted"
    ToolExecutionCompleted = "ToolExecutionCompleted"
    ToolExecutionFailed = "ToolExecutionFailed"
    ToolRecovered = "ToolRecovered"
    ToolPolicyRejected = "ToolPolicyRejected"


class Event(BaseModel):
    """A single recorded event — the atom of the Historian's timeline.

    Fields match docs/historian.md exactly:
      timestamp, session_id, tool_name, event_type, metadata.
    """

    timestamp: float = Field(default_factory=time.time)
    session_id: str
    tool_name: str
    event_type: EventType
    metadata: dict[str, Any] = Field(default_factory=dict)


Subscriber = Callable[[Event], None]


class EventBus:
    """Simple synchronous publish/subscribe bus.

    Tools publish events here; the Historian (and any future observers)
    subscribe. No tool ever calls the Historian directly — the bus is the
    only coupling point (per AGENTS.md).
    """

    def __init__(self) -> None:
        self._subscribers: list[Subscriber] = []

    def subscribe(self, callback: Subscriber) -> None:
        """Register a subscriber to receive all future events."""
        self._subscribers.append(callback)

    def unsubscribe(self, callback: Subscriber) -> None:
        """Remove a previously registered subscriber."""
        self._subscribers = [s for s in self._subscribers if s != callback]

    def publish(self, event: Event) -> None:
        """Deliver an event to every registered subscriber."""
        for subscriber in self._subscribers:
            subscriber(event)
