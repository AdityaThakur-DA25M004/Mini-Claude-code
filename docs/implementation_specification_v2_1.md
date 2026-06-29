# Implementation Specification V2.1

This document converts Architecture Roadmap V2.1 into an engineering specification. It is the implementation source of truth.

## 1. Canonical Domain Models

All canonical models should be immutable by default, versioned, JSON-serializable, typed, and safe to persist. Use Pydantic models for validation-facing contracts and dataclasses only for purely internal lightweight values.

| Model | Purpose | Required Fields | Optional Fields | Lifecycle / Validation |
|---|---|---|---|---|
| `Run` | Durable execution container | `run_id`, `session_id`, `state`, `created_at`, `updated_at`, `goal`, `budget_state` | `parent_run_id`, `checkpoint_id`, `approval_state`, `metadata` | Created by Run Manager; state transitions only through state machine |
| `RunState` | Execution state enum | `Pending`, `Planning`, `Retrieving`, `WaitingApproval`, `Editing`, `Testing`, `Reviewing`, `Verifying`, `Paused`, `Completed`, `Failed`, `Cancelled` | none | Only valid transitions accepted |
| `ExecutionPlan` | Planner DAG | `plan_id`, `run_id`, `tasks`, `created_at`, `version` | `assumptions`, `risks`, `success_criteria` | Immutable revisioned snapshots; new revision on replan |
| `Task` | Executable plan unit | `task_id`, `plan_id`, `description`, `status`, `dependencies` | `tool_candidates`, `context_requirements`, `risk` | Status changes recorded as events |
| `TaskStatus` | Task lifecycle | `Pending`, `Ready`, `Running`, `Blocked`, `Succeeded`, `Failed`, `Skipped` | none | Dependency rules enforced by scheduler |
| `ContextBundle` | Model-ready context package | `bundle_id`, `run_id`, `items`, `token_count`, `created_at` | `compression_summary`, `cache_key`, `provenance` | Built by Context Manager; immutable after use |
| `RetrievalQuery` | Structured retrieval request | `query_id`, `run_id`, `text`, `scope`, `k` | `symbols`, `files`, `repos`, `graph_hints` | Must declare intended use: planning/editing/review |
| `RetrievalResult` | Ranked retrieval output | `result_id`, `query_id`, `items`, `confidence`, `created_at` | `rerank_trace`, `scores`, `diagnostics` | Must include provenance and score source |
| `RepositoryNode` | Repo graph entity | `node_id`, `repo_id`, `type`, `path_or_symbol` | `owner`, `layer`, `metadata` | Versioned by index version |
| `RepositoryEdge` | Repo graph relationship | `edge_id`, `from_node`, `to_node`, `type`, `weight` | `confidence`, `source` | No dangling endpoints allowed |
| `Patch` | Proposed code change | `patch_id`, `run_id`, `strategy`, `target_files`, `diff` | `ast_ops`, `reason`, `risk` | Proposed before applied; validated by Patch Engine |
| `PatchResult` | Patch outcome | `patch_id`, `applied`, `validated`, `rolled_back` | `errors`, `format_result`, `lint_result` | Must reference snapshot when mutating |
| `WorkspaceSnapshot` | Rollback point | `snapshot_id`, `workspace_id`, `created_at`, `file_hashes` | `git_ref`, `artifact_path` | Created before mutation |
| `WorkspaceState` | Current workspace view | `workspace_id`, `root`, `dirty_files`, `open_files`, `git_status` | `patch_queue`, `temp_artifacts` | Owned by Workspace Manager |
| `ToolInvocation` | Tool execution request | `invocation_id`, `run_id`, `tool_name`, `args`, `started_at` | `task_id`, `parent_invocation_id`, `policy` | Created by Tool Executor |
| `ToolResult` | Tool execution result | `invocation_id`, `status`, `duration_ms` | `output`, `error`, `retryable`, `artifacts` | Must classify failure |
| `MemoryRecord` | Durable memory item | `memory_id`, `type`, `content`, `confidence`, `provenance`, `created_at` | `expires_at`, `last_validated_at`, `scope` | Writes require provenance and confidence |
| `EvaluationResult` | Eval/benchmark output | `eval_id`, `suite`, `run_id`, `score`, `created_at` | `failures`, `cost`, `latency` | Used by learning pipeline |
| `ApprovalRequest` | Human approval gate | `approval_id`, `run_id`, `action`, `risk`, `requested_at` | `expires_at`, `context`, `policy` | Blocks run in `WaitingApproval` |
| `ApprovalDecision` | Approval outcome | `approval_id`, `decision`, `decided_at`, `actor` | `reason`, `constraints` | Immutable audit artifact |
| `BudgetState` | Budget accounting | `run_id`, `token_used`, `cost_usd`, `latency_ms`, `retry_count` | `limits`, `remaining` | Updated after model/tool calls |
| `PlannerDecision` | Auditable planner output | `decision_id`, `run_id`, `component`, `decision`, `rationale` | `confidence`, `alternatives` | Used for debugging and UI |
| `Event` | System event | `event_id`, `event_version`, `event_type`, `timestamp`, `run_id`, `correlation_id`, `payload` | `parent_event_id`, `actor`, `redaction_level` | Append-only |
| `TelemetryRecord` | Metric/span record | `record_id`, `run_id`, `name`, `duration_ms`, `status` | `attributes`, `cost`, `tokens` | Redacted before export |

Versioning strategy: every persisted model includes `schema_version`. Add fields only as optional first. Breaking schema changes require migration code and compatibility readers.

## 2. Subsystem Interfaces

### Run Manager

Responsibilities: create runs, enforce state machine, checkpoints, pause/resume, cancellation, progress, persistence.

Inputs: user goal, session ID, budget, feature flags.

Outputs: `Run`, state transitions, checkpoints.

Events: `RunCreated`, `RunStateChanged`, `RunCheckpointed`, `RunCompleted`, `RunFailed`.

Dependencies: storage, Event Bus, Budget Manager, Approval Engine.

Recovery: reload latest checkpoint; transition to `Failed` only after unrecoverable persistence or policy error.

### Planner Stack

Responsibilities: goal planning, decomposition, execution DAG, recovery planning, reflection, verification gate.

Inputs: `Run`, user goal, context bundles, tool metadata, budget state.

Outputs: `ExecutionPlan`, `Task`, `PlannerDecision`.

Events: `PlanCreated`, `PlanUpdated`, `PlannerDecisionMade`.

Dependencies: Context Manager, Tool Registry, Model Router, Repository Intelligence.

### Context Manager

Responsibilities: prompt assembly, retrieval packing, memory packing, history selection, compression, token budgeting, cache reuse.

Inputs: task intent, retrieval results, memory records, conversation history, model context limits.

Outputs: `ContextBundle`.

Events: `ContextBuilt`, `ContextCompressed`, `ContextCacheHit`.

Dependencies: Retrieval, Memory, Model Router, Budget Manager.

### Repository Intelligence

Responsibilities: repo graph, symbol/import/call graph, ownership, change frequency, layer awareness, impact hints.

Inputs: indexed files, git metadata, AST data.

Outputs: graph nodes/edges, ranked evidence, impact candidates.

Events: `RepositoryGraphBuilt`, `RepositoryGraphUpdated`.

Dependencies: Index Manager, Retrieval.

### Index Manager

Responsibilities: incremental indexing, stale detection, cache invalidation, background indexing, versioned indexes, rebuild policy.

Inputs: workspace files, repo sources, git status, file hashes.

Outputs: index version, manifest, invalidation report.

Events: `IndexStarted`, `IndexCompleted`, `IndexInvalidated`, `IndexRebuilt`.

### Retrieval

Responsibilities: hybrid search, symbol search, graph-aware ranking, confidence scoring.

Inputs: `RetrievalQuery`.

Outputs: `RetrievalResult`.

Events: `RetrievalExecuted`.

Fallback order: graph+hybrid -> hybrid -> vector -> lexical.

### Workspace Manager

Responsibilities: workspace state, dirty/open files, patch queue, snapshots, rollback metadata, git status, temp artifacts.

Inputs: workspace root, file operations, patch requests.

Outputs: `WorkspaceState`, `WorkspaceSnapshot`.

Events: `WorkspaceOpened`, `WorkspaceSnapshotCreated`, `WorkspaceRolledBack`.

### Patch Engine

Responsibilities: strategy selection, AST/text/regex/rename/refactor/multi-file patches, diff generation, validation, formatting, linting, rollback.

Inputs: edit intent, target files, repository graph, workspace state.

Outputs: `Patch`, `PatchResult`.

Events: `PatchProposed`, `PatchApplied`, `PatchValidated`, `PatchRolledBack`.

### Tool Orchestrator

Responsibilities: registry, capability resolution, selection, scheduling, execution, recovery.

Inputs: tasks, tool metadata, policy, context, budget.

Outputs: `ToolInvocation`, `ToolResult`.

Events: `ToolSelected`, `ToolStarted`, `ToolCompleted`, `ToolFailed`.

### Approval Engine

Responsibilities: classify risky actions, request approval, store decisions, enforce policy.

Inputs: proposed action, risk metadata, actor/session.

Outputs: `ApprovalRequest`, `ApprovalDecision`.

Events: `ApprovalRequested`, `ApprovalGranted`, `ApprovalDenied`.

### Model Router

Responsibilities: select model by task type, confidence, context size, budget, fallback hierarchy.

Inputs: task, context estimate, budget, model registry.

Outputs: model choice and routing rationale.

Events: `ModelSelected`, `ModelFallbackUsed`.

### Memory

Responsibilities: read/write typed memories with provenance, freshness, confidence, expiration.

Inputs: candidate memory, query, scope.

Outputs: `MemoryRecord` list.

Events: `MemoryWritten`, `MemoryExpired`, `MemoryRetrieved`.

### Sandbox

Responsibilities: isolated execution, replay metadata, resource limits.

Inputs: command/test request, workspace snapshot, policy.

Outputs: execution result, artifacts.

Events: `SandboxStarted`, `SandboxCompleted`, `SandboxTimedOut`.

### Verification

Responsibilities: success criteria checking, tests, review gate, risk-based verification.

Inputs: plan, patch results, tests, reviews, impact analysis.

Outputs: verification decision.

Events: `VerificationStarted`, `VerificationCompleted`.

### Evaluation

Responsibilities: benchmarks, metrics, failure reports, learning candidates.

Inputs: suite definition, agent config, repos/tasks.

Outputs: `EvaluationResult`.

Events: `EvaluationStarted`, `EvaluationCompleted`, `LearningCandidateCreated`.

### Historian

Responsibilities: subscribe to events, persist timeline, summaries, resume packets.

Constraint: never called directly from business logic.

### Telemetry

Responsibilities: spans, metrics, cost/latency/tokens, diagnostics.

Inputs: subsystem records.

Outputs: `TelemetryRecord`, dashboards.

## 3. Module Structure

```text
agent/
  run_manager/
  planning/
  context/
  tools/
  workspace/
  memory/
  historian/

capabilities/
  registry.py
  contracts.py
  adapters.py

repository_intelligence/
  index_manager.py
  manifest.py
  graph.py
  extractors.py
  ranking.py
  impact.py

retrieval/
  provider.py
  hybrid.py
  symbols.py
  pipeline.py
  store.py
  reranker.py
  chunker.py

patch_engine/
  models.py
  engine.py
  strategies/
  validation.py
  formatting.py
  rollback.py

policy/
  approval.py
  budget.py
  routing.py
  config.py

models/
  provider.py
  router.py
  registry.py

sandbox/
  executor.py
  policy.py
  replay.py

verification/
  runner.py
  test_selection.py
  coverage.py
  review_gate.py

evaluation/
  runner.py
  suites.py
  metrics.py
  failure_analysis.py

observability/
  telemetry.py
  metrics.py
  tracing.py
  redaction.py

mcp_tools/
  server.py
  repository.py
  historian.py
  diagnostics.py
  contracts.py

ui/
  app.py
  components/
```

Dependency rule: UI/MCP depend inward. Core subsystems communicate through interfaces and models. Historian depends on events, not business services.

## 4. Development Rules

- Raise typed domain errors internally; convert to structured results at boundaries.
- Use structured logs with `run_id`, `correlation_id`, subsystem, severity.
- Emit events for every state transition, tool call, patch, approval, budget update, test, and memory write.
- Use central config; no direct environment reads outside config.
- Implement one default provider first.
- Use dependency injection for providers.
- Use locks or transactions for shared stores.
- One writer per workspace; parallel reads allowed unless patch pending.
- Preserve existing `agent.capabilities` and MCP tool names.

## 5. Error Taxonomy

| Error | Meaning | Recoverability | Retry Policy | Severity |
|---|---|---|---|---|
| `PlannerError` | invalid/dead plan | often recoverable | replan once within budget | warning/error |
| `RetrievalError` | search/index failure | recoverable with fallback | fallback retrieval | warning |
| `WorkspaceError` | file state/lock/snapshot issue | sometimes | no retry if consistency risk | error |
| `PatchError` | invalid patch/apply failure | recoverable | alternate strategy once | warning/error |
| `ToolError` | tool invocation failed | depends | by tool metadata | warning |
| `ApprovalError` | missing/denied approval | recoverable by safer plan | no automatic retry | info/warning |
| `SandboxError` | execution isolation failure | sometimes | retry once if infra timeout | error |
| `MemoryError` | memory read/write failed | usually non-fatal | best-effort retry | warning |
| `VerificationError` | unable to verify success | recoverable | rerun or escalate tests | error |
| `ConfigurationError` | invalid config/policy | non-recoverable | no retry | critical |

## 6. Event Contracts

Base schema:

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
- `severity`
- `redaction_level`
- `payload_schema`
- `payload`

Rules:

- Event version starts at `1`.
- Payloads must match declared schema.
- `correlation_id` follows one user request/run flow.
- `parent_event_id` links nested events.
- Events are append-only and idempotent by `event_id`.
- Ordering is by timestamp plus insertion sequence.
- Redaction levels: `public`, `internal`, `sensitive`, `secret`.
- Secret payload fields are never persisted in historian.

## 7. Concurrency Model

- Parallel retrieval is allowed for independent providers and repos.
- Parallel tool execution is initially allowed only for read-only tools.
- Workspace writes are serialized by workspace lock.
- Patch application is always serialized.
- Test execution may run in parallel only across isolated snapshots/workspaces.
- Planner updates require Run Manager checkpoint lock.
- Cancellation propagates Run Manager -> scheduler -> tool executor -> sandbox.
- Fixed lock order: Run -> Workspace -> Patch Queue -> Sandbox.
- Approval waits release workspace locks.
- Recovery must not mutate workspace without a fresh snapshot.

## 8. Testing Strategy

| Subsystem | Required Tests |
|---|---|
| Run Manager | state transition unit tests, checkpoint integration, cancellation tests |
| Planner Stack | golden DAGs, recovery scenarios, reflection/verification tests |
| Context Manager | token budget tests, dedupe tests, compression golden tests |
| Repository Intelligence | graph fixture tests, stale index tests, ranking golden tests |
| Retrieval | precision benchmarks, fallback tests, confidence calibration |
| Workspace Manager | lock tests, dirty file tests, snapshot rollback tests |
| Patch Engine | strategy unit tests, golden diffs, conflict/rollback tests |
| Tool Orchestrator | registry contract tests, scheduler tests, recovery tests |
| Approval Engine | policy matrix tests, deny/grant tests, audit tests |
| Model Router | routing policy tests, fallback tests, budget tests |
| Memory | provenance tests, expiration tests, learning validation tests |
| Sandbox | timeout/resource tests, replay tests, production policy tests |
| Verification | impact/test selection tests, flaky simulation, review gate tests |
| Evaluation | benchmark smoke tests, failure analysis tests |
| Historian | event subscription tests, no direct business-call tests |
| Telemetry | redaction tests, metric completeness tests |

