# Developer Playbook V2.1

This playbook is the daily implementation guide for Architecture Roadmap V2.1 and Implementation Specification V2.1. It standardizes how engineers implement, test, debug, review, and evolve the approved system.

## 1. Implementation Principles

| Principle | Rule | Why |
|---|---|---|
| Backward compatibility first | Preserve existing `agent.capabilities`, MCP tool names, UI flows, and response keys. | Current users and tests must keep working while architecture evolves. |
| Feature flags before replacement | New paths start disabled or report-only. | Enables safe rollout and rollback. |
| Small incremental PRs | One focused behavior change per PR. | Easier review, safer rollback, less architectural drift. |
| Event-first architecture | Lifecycle actions emit structured events. Historian observes only events. | Debuggability, auditability, resume, and learning depend on facts. |
| Provider abstraction | Depend on provider interfaces, not concrete implementations. | Enables future retrieval/model/memory/tool changes without rewrites. |
| Immutable models | Canonical models are immutable and versioned. | Prevents hidden mutation bugs and simplifies replay. |
| Test before merge | No subsystem merges without unit and failure-path tests. | Autonomous systems fail in edges, not happy paths. |
| One owner per subsystem | Each subsystem has one accountable module owner. | Prevents duplicated logic and unclear boundaries. |
| Fail safely | On uncertainty, stop, rollback, request approval, or degrade to read-only. | Protects user code and credentials. |
| Never bypass approval/workspace protections | All risky actions go through Approval Engine and Workspace Manager. | Safety policies must be enforceable, not prompt-dependent. |

## 2. Request Sequence Diagrams

### User Request

```mermaid
sequenceDiagram
User->>RunManager: submit goal
RunManager->>Planner: create plan
Planner->>ContextManager: request context
ContextManager->>Retrieval: retrieve evidence
Retrieval-->>ContextManager: results
ContextManager-->>Planner: context bundle
Planner->>ToolOrchestrator: execute tasks
ToolOrchestrator-->>RunManager: task results
RunManager->>Historian: events via Event Bus
RunManager-->>User: response
```

### Repository Question

```mermaid
sequenceDiagram
User->>RunManager: ask repo question
RunManager->>Planner: classify as read-only
Planner->>ContextManager: build answer context
ContextManager->>Retrieval: hybrid/symbol/graph search
Retrieval-->>ContextManager: ranked results
ContextManager->>ModelRouter: select answer model
ModelRouter-->>Planner: model choice
Planner-->>RunManager: answer with citations
RunManager->>Historian: RetrievalExecuted + RunCompleted
RunManager-->>User: answer
```

### Multi-File Code Modification

```mermaid
sequenceDiagram
User->>RunManager: request change
RunManager->>Planner: plan
Planner->>ContextManager: context for edit
ContextManager->>Retrieval: retrieve symbols/files/graph
Planner->>ToolOrchestrator: schedule edit tasks
ToolOrchestrator->>WorkspaceManager: open workspace + snapshot
WorkspaceManager->>PatchEngine: propose multi-file patch
PatchEngine-->>WorkspaceManager: patch + diff
WorkspaceManager->>PatchEngine: apply validated patch
ToolOrchestrator->>Verification: run tests/review
Verification-->>RunManager: pass/fail
RunManager->>Historian: patch/test/review events
RunManager-->>User: summary + diff + verification
```

### Bug Fix

```mermaid
sequenceDiagram
User->>RunManager: report bug
RunManager->>Planner: decompose reproduce/fix/verify
Planner->>ContextManager: gather bug context
ContextManager->>Retrieval: retrieve related code/tests/history
ToolOrchestrator->>Verification: reproduce failure
Verification-->>Planner: failure evidence
Planner->>PatchEngine: request fix through workspace
PatchEngine->>WorkspaceManager: validate/apply patch
ToolOrchestrator->>Verification: rerun targeted tests
Verification-->>RunManager: verified
RunManager->>Historian: failure + fix + tests
RunManager-->>User: fix summary
```

### Code Review

```mermaid
sequenceDiagram
User->>RunManager: request review
RunManager->>Planner: classify review
Planner->>ContextManager: assemble diff/context
ContextManager->>Retrieval: retrieve impacted symbols
ToolOrchestrator->>Verification: review gate
Verification-->>RunManager: findings
RunManager->>Historian: ReviewCompleted
RunManager-->>User: review report
```

### Test Execution

```mermaid
sequenceDiagram
User->>RunManager: run tests
RunManager->>Planner: create test task
Planner->>ToolOrchestrator: schedule test
ToolOrchestrator->>WorkspaceManager: inspect state
ToolOrchestrator->>Verification: execute tests
Verification->>Sandbox: isolated execution
Sandbox-->>Verification: result
Verification-->>RunManager: pass/fail
RunManager->>Historian: TestsCompleted
RunManager-->>User: test result
```

### Rollback

```mermaid
sequenceDiagram
User->>RunManager: request rollback
RunManager->>WorkspaceManager: locate snapshot
WorkspaceManager->>PatchEngine: rollback patch metadata
PatchEngine-->>WorkspaceManager: rollback plan
WorkspaceManager-->>RunManager: restored state
RunManager->>Historian: PatchRolledBack
RunManager-->>User: rollback summary
```

### Approval-Required Action

```mermaid
sequenceDiagram
Planner->>ApprovalEngine: request risky action approval
ApprovalEngine-->>RunManager: approval request
RunManager->>User: approval prompt
User->>ApprovalEngine: grant/deny
ApprovalEngine-->>RunManager: decision
RunManager->>ToolOrchestrator: continue or cancel
RunManager->>Historian: ApprovalGranted/Denied
```

### Resume From Checkpoint

```mermaid
sequenceDiagram
User->>RunManager: resume run
RunManager->>RunManager: load checkpoint
RunManager->>WorkspaceManager: restore workspace state
RunManager->>Planner: resume active plan
Planner->>ContextManager: refresh stale context
ContextManager->>Retrieval: refresh if needed
ToolOrchestrator->>Verification: continue next task
RunManager->>Historian: RunResumed
RunManager-->>User: resumed progress
```

### Evaluation Run

```mermaid
sequenceDiagram
User->>Evaluation: start suite
Evaluation->>RunManager: create run per task
RunManager->>Planner: solve task
Planner->>ContextManager: build context
ToolOrchestrator->>WorkspaceManager: apply changes if needed
Verification-->>Evaluation: result
Evaluation->>Memory: candidate lessons through validation
Evaluation->>Historian: EvaluationCompleted
Evaluation-->>User: metrics report
```

## 3. Ownership Matrix

| Model | Creator | Owner | Readers | Allowed Modifiers | Deletion | Persistence |
|---|---|---|---|---|---|---|
| `Run` | Run Manager | Run Manager | all subsystems | Run Manager only | retain by policy | durable |
| `ExecutionPlan` | Planner | Planner Stack | Run Manager, UI, tools | Planner via new revision | retain with run | durable |
| `Task` | Planner | Planner Stack | scheduler, UI | Scheduler status only | retain with plan | durable |
| `ContextBundle` | Context Manager | Context Manager | Planner, Model Router | none | cache expiry | durable/cache |
| `Patch` | Patch Engine | Patch Engine | Workspace, UI, Verification | none after creation | retain with run | durable |
| `WorkspaceSnapshot` | Workspace Manager | Workspace Manager | Patch, Run Manager | none | retention policy | durable/artifact |
| `ToolInvocation` | Tool Executor | Tool Orchestrator | Run Manager, Historian | executor finalizes | retain with run | durable |
| `MemoryRecord` | Memory | Memory | Planner, Context, Retrieval | Memory validation only | expiration | durable |
| `ApprovalRequest` | Approval Engine | Approval Engine | Run Manager, UI | Approval Engine | audit retention | durable |
| `BudgetState` | Budget Manager | Budget Manager | Planner, Router, UI | Budget Manager | retain with run | durable |
| `Event` | emitting subsystem | Event Bus/Historian | Historian, telemetry, audit | none | retention policy | append-only |
| `TelemetryRecord` | subsystem/telemetry | Telemetry | dashboards | none | metrics retention | durable/aggregated |

## 4. Configuration Precedence

Highest wins:

```text
CLI arguments
Environment variables
Workspace config
Project config
System defaults
```

Conflict resolution:

- CLI overrides all for current process only.
- Environment variables configure deployment/runtime.
- Workspace config controls repo-specific behavior.
- Project config controls checked-in defaults.
- System defaults are safe and conservative.
- Security policies may only become stricter at lower levels unless explicitly allowed in local dev.
- Feature flags must log their resolved source.

## 5. CI/CD Pipeline

Required stages:

1. Formatting
2. Linting
3. Type checking
4. Unit tests
5. Integration tests
6. Contract tests
7. Golden tests
8. Regression tests
9. Benchmarks
10. Performance tests
11. Security checks
12. Coverage gates
13. Release gates
14. Deployment gates
15. Rollback policy validation

## 6. Performance Budgets

| Operation | Target |
|---|---:|
| Event emission | < 5 ms p95 |
| Telemetry overhead | < 2% runtime |
| Checkpoint creation | < 200 ms p95 |
| Memory retrieval | < 100 ms p95 |
| Context building | < 750 ms p95 excluding model calls |
| Retrieval | < 1.5 s p95 for indexed repo |
| Planner first plan | < 5 s p95 excluding large-model latency |
| Patch generation | < 5 s p95 excluding model calls |
| Patch validation | < 2 s p95 for small patch |
| Index stale check | < 500 ms p95 |
| Incremental index update | < 5 s p95 for changed files |
| Tool execution overhead | < 100 ms excluding tool runtime |
| Verification startup | < 1 s before tests begin |

## 7. Security Model

Trust boundaries:

- Filesystem: all reads/writes through Workspace Manager or approved read capability.
- Network: denied unless policy and approval allow.
- Secrets: never persisted in events, historian, telemetry, memory, or context bundles.
- Approval Engine: mandatory for destructive/public/production actions.
- Sandbox: Docker required in production mode; subprocess fallback is local only.
- Workspace isolation: one workspace root; no symlink/path traversal escape.
- MCP permissions: external MCP exposes only policy-approved tools.
- Telemetry redaction: redact before export and persistence.
- Historian visibility: historian stores facts/events, not inferred secrets.
- Credentials: loaded only through config/secret provider.

## 8. Observability Playbook

| Subsystem | Logs | Metrics | Traces | Diagnostics |
|---|---|---|---|---|
| Run Manager | state transitions | run success/fail/cancel | run lifecycle | stuck state, checkpoint age |
| Planner | decisions/replans | planner success, replan count | plan creation | failed assumptions |
| Context | bundle size | token use, compression rate | context build | duplicate removal, cache hit |
| Retrieval | query/result count | precision, latency, confidence | retrieval stages | ranking breakdown |
| Index | stale/rebuild | index age, update latency | indexing | invalidation reason |
| Workspace | locks/snapshots | dirty files, rollback count | file ops | lock owner |
| Patch | strategy/result | patch acceptance, rollback freq | patch lifecycle | validation errors |
| Tools | selected/executed | success rate, retry count | tool invocation | failure class |
| Approval | requested/decision | approval frequency, timeout | approval wait | policy reason |
| Budget | spend updates | cost/task, tokens/task | budget updates | exhaustion reason |
| Sandbox | command class | timeout/resource use | execution | replay ID |
| Memory | writes/retrieval | hit rate, stale count | memory query | confidence/provenance |
| Eval | suite results | pass rate, cost, latency | eval run | failure categories |

## 9. ADR Template

```text
# ADR: Title

Date:
Status:
Owners:

## Problem
What decision is needed?

## Decision
What was chosen?

## Alternatives
What else was considered?

## Trade-offs
Benefits and costs.

## Consequences
Operational, implementation, and maintenance impact.

## Migration Impact
How existing behavior remains compatible.

## Review Date
When to revisit.
```

Example ADR topics:

- Run Manager
- Patch Engine
- Context Manager
- Repository Intelligence

## 10. Code Review Checklist

- Architecture compliance
- Compatibility
- Events
- Logging
- Errors
- Tests
- Concurrency
- Security
- Performance
- Documentation
- Migration
- Configuration
- Feature flags
- Provider interfaces

## 11. Common Failure Scenarios

| Failure | Symptoms | Root Cause | Detection | Recovery | Prevention |
|---|---|---|---|---|---|
| Planner loop | repeated replans | unclear goal/tool failure | high replan count | stop with blocked reason | max replans, reflection |
| Retrieval failure | no/poor context | stale index/provider error | low confidence | fallback retrieval | Index Manager health |
| Patch conflict | apply fails | changed file/context drift | PatchError | refresh workspace, replan | snapshots, validation |
| Workspace corruption | dirty unexpected files | unsafe mutation | state mismatch | rollback snapshot | manager-only writes |
| Index staleness | wrong file evidence | edits not indexed | stale check | incremental update | versioned index |
| Approval timeout | run waiting | no decision | approval age metric | cancel or safer plan | clear UI prompts |
| Memory pollution | bad repeated advice | unvalidated lesson | low success after memory | expire/quarantine | validation thresholds |
| Tool crash | tool error result | bug/env issue | ToolFailed | retry/fallback/replan | contract tests |
| Model failure | API error/empty output | provider outage | ModelProvider error | fallback model | routing hierarchy |
| Checkpoint corruption | resume fails | partial write | checksum/load error | previous checkpoint | atomic writes |

## 12. Engineering Governance

- Versioning: semantic version internal packages; event/model schemas have independent versions.
- Deprecation: mark deprecated, keep one release window, add migration docs.
- Release cadence: milestone branches merge continuously; tagged releases after stable feature-flag cycle.
- Migration policy: additive first, reversible when possible, tested with old data.
- Feature flag lifecycle: introduce disabled/report-only, enable in tests, enable local, enable default, remove old path later.
- Schema evolution: optional fields first; required fields only after migration.
- API compatibility: `agent.capabilities` and MCP public tools require compatibility tests.
- MCP compatibility: old tool names and basic response shapes remain.
- Documentation updates: every interface/config/event change updates docs in same PR.

