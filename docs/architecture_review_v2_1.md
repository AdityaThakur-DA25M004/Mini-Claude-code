# Architecture Review V2.1

## Executive Review

Architecture Roadmap V2.1 is approved as the architecture baseline. It preserves the existing project philosophy while adding the production-grade boundaries needed for a state-of-the-art autonomous coding agent.

The architecture is scalable, modular, and production-aligned. V2.1 clarifies ownership boundaries that matter before implementation begins:

- Tool Orchestrator decomposition
- Context Manager
- Index Manager
- Patch strategy layer
- Formal Run Manager state machine
- Provider interfaces
- Versioned event architecture
- Layered configuration
- Learning validation
- Operational metrics

These refinements are additive and backward compatible.

## Architecture Strengths

- Correct separation of concerns: Run Manager owns lifecycle; Planner Stack owns reasoning; Workspace Manager owns workspace state; Patch Engine owns edits.
- Backward-compatible evolution: existing `agent.capabilities`, LangGraph flow, MCP names, and UI workflows remain stable.
- Production-minded safety: Approval Engine, sandbox policy, rollback, replay, and budget control are appropriate for autonomous coding.
- Good extensibility direction: Internal Capability Registry plus external MCP adapter avoids coupling internals to MCP.
- Strong event philosophy: Historian remains an observer, not a planner dependency.
- Executable milestone structure: the roadmap is practical and can be implemented through reviewable PRs.

## Remaining Weaknesses Addressed

### Tool Orchestrator Scope

The Tool Orchestrator must be internally decomposed into:

- Tool Registry
- Capability Resolver
- Tool Selector
- Execution Scheduler
- Tool Executor
- Recovery Handler

This prevents one orchestrator class from becoming a second planner and improves testability.

### Context Assembly Risk

Prompt assembly, retrieval packing, memory injection, and token budgeting require a dedicated Context Manager to avoid fragmentation across planner, retrieval, and model code.

### Index Lifecycle Risk

Index freshness, stale detection, background indexing, and versioned indexes require a dedicated Index Manager under Repository Intelligence.

### Patch Strategy Risk

Patch Engine must support strategy-based patching:

- AST patch
- Text patch
- Regex patch
- Rename
- Refactor
- Multi-file transformation

The engine selects the lowest-risk strategy that satisfies the edit.

### Run Lifecycle Risk

Run Manager must enforce a formal state machine for resume, cancellation, approval waits, retries, and debugging.

## Run State Machine

States:

- `Pending`
- `Planning`
- `Retrieving`
- `WaitingApproval`
- `Editing`
- `Testing`
- `Reviewing`
- `Verifying`
- `Paused`
- `Completed`
- `Failed`
- `Cancelled`

Valid transitions:

```text
Pending -> Planning
Planning -> Retrieving
Planning -> WaitingApproval
Planning -> Editing
Planning -> Failed
Retrieving -> Planning
Retrieving -> Editing
Retrieving -> Failed
WaitingApproval -> Planning
WaitingApproval -> Editing
WaitingApproval -> Cancelled
Editing -> Testing
Editing -> Reviewing
Editing -> Failed
Testing -> Editing
Testing -> Reviewing
Testing -> Verifying
Testing -> Failed
Reviewing -> Editing
Reviewing -> Verifying
Reviewing -> Failed
Verifying -> Completed
Verifying -> Planning
Verifying -> Failed
Any active state -> Paused
Paused -> previous active state
Any active state -> Cancelled
```

## Event Architecture

Base event fields:

- `event_id`
- `event_version`
- `event_type`
- `timestamp`
- `run_id`
- `session_id`
- `correlation_id`
- `parent_event_id`
- `source`
- `actor`
- `payload`
- `payload_schema`
- `severity`
- `redaction_level`

Core events:

- `RunCreated`
- `RunStateChanged`
- `PlanCreated`
- `PlanUpdated`
- `ContextBuilt`
- `RetrievalExecuted`
- `ToolSelected`
- `ToolStarted`
- `ToolCompleted`
- `ToolFailed`
- `PatchProposed`
- `PatchApplied`
- `PatchRolledBack`
- `TestsStarted`
- `TestsCompleted`
- `ReviewCompleted`
- `ApprovalRequested`
- `ApprovalGranted`
- `ApprovalDenied`
- `BudgetUpdated`
- `MemoryWritten`
- `LearningCandidateCreated`
- `LearningCandidateValidated`
- `ErrorRaised`

## Provider Interfaces

Explicit internal interfaces should exist for:

- `RetrievalProvider`
- `PlannerProvider`
- `MemoryProvider`
- `ToolProvider`
- `PatchProvider`
- `ModelProvider`
- `WorkspaceProvider`
- `EvaluatorProvider`

These are internal Python contracts first. MCP remains an external adapter.

## Configuration Review

Configuration must separate runtime config from developer config.

Runtime config:

- Feature flags
- Routing policies
- Sandbox policies
- Memory policies
- Approval policies
- Telemetry settings
- Model configuration
- Budget limits

Developer config:

- Local defaults
- Test settings
- Fixture paths
- Debug logging
- Mock providers
- Unsafe local-only overrides

## Learning Validation

Continuous Learning must validate lessons before memory write:

```text
Failure
  -> Candidate Lesson
  -> Validation
  -> Confidence Score
  -> Memory Write / Reject / Quarantine
```

Confidence thresholds:

- `>= 0.85`: durable memory
- `0.60 - 0.84`: provisional memory with expiration
- `< 0.60`: quarantine or discard

## Operational Metrics

Required production metrics:

- Planner success rate
- Retrieval precision
- Tool success rate
- Retry count
- Rollback frequency
- Approval frequency
- Patch acceptance rate
- Latency
- Cost per successful task
- Context efficiency
- Verification pass rate
- Replan frequency
- Cancellation rate

## Risk Assessment

| Risk | Severity | Mitigation |
|---|---:|---|
| Too many abstractions too early | Medium | Implement interfaces with one default provider first |
| Context Manager becomes model-specific | Medium | Keep model-specific formatting in ModelProvider |
| Index Manager slows development | Medium | Start by wrapping existing index behavior |
| Patch strategies become inconsistent | High | Shared patch result contract and validation pipeline |
| State machine too rigid | Medium | Allow explicit `Failed` reason and recovery transition through planner |
| Event schema churn | Medium | Version events from day one |
| Learning pollution | High | Require validation, confidence, provenance, expiration |
| Tool scheduler race conditions | High | Start sequential, add parallel execution only for read-only tools |
| Config complexity | Medium | Separate runtime policy from developer defaults |

## Final Verdict

Architecture Roadmap V2.1 is approved for implementation.

Implementation guidance:

- Keep `agent.capabilities` backward compatible.
- Add Run Manager state machine before advanced planner work.
- Add Context Manager before multi-agent/model-routing complexity grows.
- Add Index Manager before graph-aware retrieval becomes relied upon.
- Keep MCP as an external adapter.
- Keep Historian observational and event-subscribed only.
- Implement provider interfaces with one default implementation first.
- Prefer simple sequential execution first; add parallelism after contracts are stable.

