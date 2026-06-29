# Engineering Backlog V2.1

Source of truth:

- Architecture Roadmap V2.1
- Architecture Review V2.1
- Implementation Specification V2.1
- Developer Playbook V2.1

This backlog is implementation-ready and preserves the approved architecture, subsystem boundaries, and backward compatibility requirements.

## 1. Epics

| Epic | Name | Objective | Expected Outcome | Dependencies | Risk | Duration |
|---|---|---|---|---|---|---|
| E1 | Execution Foundation | Add durable run lifecycle, state machine, checkpoints, budget tracking, and model routing foundation | Every execution has run ID, state, budget, checkpoint, and observable lifecycle | none | Medium | 2-3 weeks |
| E2 | Workspace & Patch System | Centralize workspace state, snapshots, rollback, and patch execution | Safe, reversible, validated file mutation | E1 partial | High | 3-4 weeks |
| E3 | Repository Intelligence | Add Index Manager, hybrid retrieval, symbol search, repo graph, ranking, stale detection | Better retrieval and impact evidence with index freshness | E1 | High | 4-5 weeks |
| E4 | Planner Stack & Tool Orchestration | Add planner components, Context Manager, tool registry, scheduler, executor, recovery | Structured plan DAGs and reliable tool execution | E1, E3 partial | High | 4-5 weeks |
| E5 | Memory & Continuous Learning | Expand typed memory and validate lessons before persistence | Durable memories with confidence, provenance, expiration | E1, E4 partial | Medium | 3-4 weeks |
| E6 | Verification, Testing & Sandbox Maturity | Add impact-based verification, replay, advanced testing hooks | Safer autonomous edits with measurable verification | E2, E3, E4 | High | 4-5 weeks |
| E7 | MCP Platform | Separate internal capability contracts from external MCP adapters | Versioned, compatible MCP platform | E4 | Medium | 2-3 weeks |
| E8 | Productization | Add approval UI, dashboards, audit/RBAC hooks, release hardening | Production-ready visibility and controls | E1-E7 | Medium | 4-6 weeks |

## 2. Features

### E1: Execution Foundation

| Feature | Purpose | Inputs | Outputs | Dependencies | Complexity |
|---|---|---|---|---|---|
| F1.1 Run Models | Canonical run/task/budget identifiers | goal, session ID | `Run`, `RunState`, model schemas | none | Medium |
| F1.2 Run State Machine | Enforce valid lifecycle transitions | current state, requested transition | accepted/rejected transition | F1.1 | Medium |
| F1.3 Checkpoint Storage | Persist resumable run state | run, plan snapshot, workspace refs | checkpoint ID | F1.1-F1.2 | Medium |
| F1.4 Run Manager | Own lifecycle, progress, cancellation | user request, run config | durable run | F1.1-F1.3 | High |
| F1.5 Budget Manager | Track cost/tokens/latency/retries | model/tool telemetry | `BudgetState` | F1.1 | Medium |
| F1.6 Model Router Foundation | Route to configured model with fallback | task type, budget | model choice | F1.5 | Medium |
| F1.7 Run UI Status | Show run state/progress | run state | UI panel | F1.4 | Medium |

### E2: Workspace & Patch System

| Feature | Purpose | Inputs | Outputs | Dependencies | Complexity |
|---|---|---|---|---|---|
| F2.1 Workspace State | Track root, dirty/open files, git status | workspace root | `WorkspaceState` | E1 | Medium |
| F2.2 Workspace Locks | Serialize writes, allow safe reads | workspace ID | lock token | F2.1 | Medium |
| F2.3 Snapshots & Rollback | Restore pre-change state | workspace state | snapshot, rollback result | F2.1 | High |
| F2.4 Patch Models | Define patch/result contracts | edit intent | `Patch`, `PatchResult` | F2.1 | Medium |
| F2.5 Patch Engine Core | Validate/apply patch via workspace | patch request | diff/result | F2.4 | High |
| F2.6 Patch Strategies | Add text, regex, AST, rename, refactor, multi-file strategies | edit intent, files | selected strategy | F2.5 | High |
| F2.7 Formatting/Lint Hooks | Validate post-patch quality | patch result | format/lint result | F2.5 | Medium |
| F2.8 Workspace/Patch Compatibility Adapter | Preserve current `write_and_test` behavior | current capability args | existing response shape | F2.5 | High |

### E3: Repository Intelligence

| Feature | Purpose | Inputs | Outputs | Dependencies | Complexity |
|---|---|---|---|---|---|
| F3.1 Index Manifest | Track indexed files/version/hash | repo files | manifest | E1 | Medium |
| F3.2 Index Manager | Incremental indexing, stale detection, rebuild | repo/workspace | index version | F3.1 | High |
| F3.3 Hybrid Retrieval | Combine vector + lexical search | query | ranked candidates | F3.2 | High |
| F3.4 Symbol Index | Search definitions/classes/functions/imports | AST/chunks | symbol results | F3.2 | Medium |
| F3.5 Repository Graph | Build file/import/call/symbol graph | index data | nodes/edges | F3.2, F3.4 | High |
| F3.6 Graph Ranking | Use graph distance/history/layer metadata | query + graph | reranked results | F3.5 | High |
| F3.7 Retrieval Confidence | Score answerability and evidence strength | results | confidence | F3.3-F3.6 | Medium |
| F3.8 Retrieval Compatibility Adapter | Preserve current `retrieve_context` string output | query/k/repos | existing output | F3.3 | Medium |

### E4: Planner Stack & Tool Orchestration

| Feature | Purpose | Inputs | Outputs | Dependencies | Complexity |
|---|---|---|---|---|---|
| F4.1 Planner Models | Define `ExecutionPlan`, `Task`, `PlannerDecision` | run goal | plan models | E1 | Medium |
| F4.2 Goal Planner | Normalize goal, constraints, success criteria | user request | goal plan | F4.1 | Medium |
| F4.3 Task Decomposer | Create inspect/edit/test/review tasks | goal | task DAG | F4.2 | High |
| F4.4 Execution Planner | Assign dependencies/tool candidates | tasks | executable DAG | F4.3 | High |
| F4.5 Recovery Planner | Respond to failure/test errors | failure evidence | revised plan | F4.4 | High |
| F4.6 Reflection Engine | Check assumptions/evidence | plan/context | reflection decision | F4.4 | Medium |
| F4.7 Verification Gate | Determine completion | plan + verification | complete/replan/fail | F4.4 | Medium |
| F4.8 Context Manager | Build token-bounded context bundles | retrieval/memory/history | `ContextBundle` | E3 partial, E5 partial | High |
| F4.9 Tool Registry | Store tool metadata/schema/policy | capabilities | registry | E1 | Medium |
| F4.10 Capability Resolver | Map task intent to tools | task | eligible tools | F4.9 | Medium |
| F4.11 Tool Selector | Rank eligible tools | tools/task/budget | selected tool | F4.10 | Medium |
| F4.12 Execution Scheduler | Order/parallelize safe tool calls | DAG | schedule | F4.11 | High |
| F4.13 Tool Executor | Invoke tools and return structured result | invocation | `ToolResult` | F4.12 | High |
| F4.14 Recovery Handler | Retry/fallback/replan classification | tool failure | recovery action | F4.13 | Medium |
| F4.15 Graph Integration | Wire planner mode behind feature flag | run | planned execution | F4.1-F4.14 | High |

### E5: Memory & Continuous Learning

| Feature | Purpose | Inputs | Outputs | Dependencies | Complexity |
|---|---|---|---|---|---|
| F5.1 Memory Models | Add typed memory records | memory content | `MemoryRecord` | E1 | Medium |
| F5.2 Memory Store Migration | Extend SQLite storage compatibly | old memory | typed tables | F5.1 | Medium |
| F5.3 Memory Retriever | Query by type/scope/confidence | query | records | F5.2 | Medium |
| F5.4 Learning Candidate Pipeline | Create candidate lessons from failures | eval/run failure | candidate lesson | E4 partial | Medium |
| F5.5 Learning Validation | Confidence/provenance/expiration gate | candidate | accepted/quarantined | F5.4 | High |
| F5.6 Context Memory Packing | Feed valid memories to Context Manager | memory query | packed memories | F4.8, F5.3 | Medium |

### E6: Verification, Testing & Sandbox

| Feature | Purpose | Inputs | Outputs | Dependencies | Complexity |
|---|---|---|---|---|---|
| F6.1 Impact Analysis | Predict affected files/tests/APIs | patch + graph | impact report | E3, E2 | High |
| F6.2 Test Selection | Select targeted tests | impact report | test plan | F6.1 | Medium |
| F6.3 Verification Runner | Execute verification strategy | plan/patch/tests | verification result | E4, F6.2 | High |
| F6.4 Sandbox Replay | Store replay metadata | sandbox run | replay record | E2 | Medium |
| F6.5 Sandbox Policy | Enforce production/local mode rules | config | allowed/denied | F6.4 | Medium |
| F6.6 Coverage Hooks | Collect coverage when available | test run | coverage report | F6.3 | Medium |
| F6.7 Flaky Detection | Repeat selected tests where configured | test plan | flaky signal | F6.3 | Medium |

### E7: MCP Platform

| Feature | Purpose | Inputs | Outputs | Dependencies | Complexity |
|---|---|---|---|---|---|
| F7.1 Capability Contracts | Versioned schemas and metadata | registry | contract docs/models | E4 | Medium |
| F7.2 MCP Adapter Refactor | External adapter over registry | contract | MCP tools | F7.1 | Medium |
| F7.3 MCP Compatibility Tests | Ensure old tools still work | MCP calls | pass/fail | F7.2 | Medium |
| F7.4 Diagnostics MCP | Read-only run/retrieval/trace tools | diagnostics | MCP responses | F7.2, telemetry | Low |

### E8: Productization

| Feature | Purpose | Inputs | Outputs | Dependencies | Complexity |
|---|---|---|---|---|---|
| F8.1 Approval Engine Core | Enforce risky action policy | action | approval request/decision | E1, E4 | High |
| F8.2 Approval UI | Display and resolve approvals | approval request | decision | F8.1 | Medium |
| F8.3 Metrics Dashboards | Show production metrics | telemetry | UI dashboards | E1-E6 | Medium |
| F8.4 Audit Events | Durable audit trail for policy actions | events | audit records | F8.1 | Medium |
| F8.5 RBAC Hooks | Local/hosted policy scaffold | user/action | allow/deny | F8.1 | High |
| F8.6 Release Hardening | config validation, docs, release gates | repo | release checklist | all | Medium |

## 3. Implementation Tasks

### E1: Execution Foundation

| Task | Title | Files to Create | Files to Modify | Dependencies | Acceptance Criteria | Rollback | Flag | Tests |
|---|---|---|---|---|---|---|---|---|
| T1.1 | Create Run Domain Models | `agent/run_manager/models.py` | package config if needed | none | `Run`, `RunState`, `BudgetState`, checkpoint refs serialize with schema version | remove unused module | none | model validation |
| T1.2 | Implement Run State Machine | `agent/run_manager/state_machine.py` | tests | T1.1 | all valid/invalid transitions tested | disable validation | none | transition matrix |
| T1.3 | Add Run Storage Interface | `agent/run_manager/storage.py` | tests | T1.1 | in-memory and SQLite-compatible contract | in-memory only | none | contract tests |
| T1.4 | Implement Checkpoint Serialization | `agent/run_manager/checkpoints.py` | tests | T1.1, T1.3 | checkpoint round-trip with run state and metadata | disable writes | `ENABLE_RUN_MANAGER` | corrupted checkpoint test |
| T1.5 | Implement Run Manager Core | `agent/run_manager/manager.py` | `agent/__init__.py` optionally | T1.1-T1.4 | lifecycle operations emit state changes | legacy graph path | `ENABLE_RUN_MANAGER` | lifecycle integration |
| T1.6 | Add Budget Manager Models | `policy/budget.py` | tests | T1.1 | token/cost/latency/retry counters update immutably | no-op report mode | none | arithmetic/limit tests |
| T1.7 | Wire Budget Updates to Model Calls | none | `agent/nodes.py`, `utils/cost.py` | T1.6 | existing model calls work; budget emitted if run exists | old `cost_usd` only | `ENABLE_RUN_MANAGER` | compatibility tests |
| T1.8 | Implement Model Router Default Provider | `models/router.py`, `models/provider.py`, `models/registry.py` | `agent/nodes.py` minimally | T1.6 | defaults to current configured model | direct config model | `ENABLE_MODEL_ROUTER` | routing tests |
| T1.9 | Add Run UI Status Panel | none | `ui/app.py` | T1.5 | displays run ID, state, cost, checkpoint status | hide panel | `ENABLE_RUN_MANAGER` | UI data-shape tests |

### E2: Workspace & Patch System

| Task | Title | Files to Create | Files to Modify | Dependencies | Acceptance Criteria | Rollback | Flag | Tests |
|---|---|---|---|---|---|---|---|---|
| T2.1 | Create Workspace State Models | `agent/workspace/state.py` | tests | T1.1 | dirty/open/git/temp artifact fields validated | unused module | none | model tests |
| T2.2 | Implement Workspace Manager Read APIs | `agent/workspace/manager.py` | workspace imports | T2.1 | load workspace state without mutation | existing `Workspace` | `ENABLE_WORKSPACE_MANAGER` | path safety |
| T2.3 | Implement Workspace Locks | `agent/workspace/locks.py` | manager | T2.2 | parallel reads allowed, writes serialized | no-op lock | `ENABLE_WORKSPACE_MANAGER` | concurrency tests |
| T2.4 | Implement Snapshot Creation | `agent/workspace/snapshots.py` | manager | T2.2 | snapshot captures hashes and rollback metadata | existing backups | `ENABLE_WORKSPACE_MANAGER` | snapshot golden |
| T2.5 | Implement Snapshot Rollback | none | `agent/workspace/snapshots.py`, manager | T2.4 | rollback restores fixture exactly | old backup path | `ENABLE_WORKSPACE_MANAGER` | rollback integration |
| T2.6 | Create Patch Models | `patch_engine/models.py` | tests | T2.1 | `Patch`, `PatchResult`, strategy enum serialize | unused module | none | model tests |
| T2.7 | Implement Text Patch Strategy | `patch_engine/strategies/text_patch.py` | tests | T2.6 | simple replacement/edit diff generated | current propose/apply | `ENABLE_PATCH_ENGINE` | golden diff |
| T2.8 | Implement Patch Engine Core | `patch_engine/engine.py` | tests | T2.6, T2.7 | text strategy selected by default | bypass engine | `ENABLE_PATCH_ENGINE` | invalid patch |
| T2.9 | Implement Patch Validation | `patch_engine/validation.py` | tests | T2.8 | rejects path escape and missing/conflicting files | disable behind flag | `ENABLE_PATCH_ENGINE` | security/failure |
| T2.10 | Wire Patch Engine into `write_and_test` | none | `agent/capabilities.py` | T2.8, T2.9 | existing response keys unchanged | old path by flag | `ENABLE_PATCH_ENGINE` | compatibility |
| T2.11 | Add Regex Patch Strategy | `patch_engine/strategies/regex_patch.py` | tests | T2.8 | constrained match-count validation | disable strategy | `ENABLE_PATCH_ENGINE` | golden/no-match |
| T2.12 | Add AST Patch Strategy Skeleton | `patch_engine/strategies/ast_patch.py` | tests | T2.8 | supports Python function/class replacement or unsupported result | disable strategy | `ENABLE_PATCH_ENGINE` | AST fixtures |
| T2.13 | Add Formatting Hook Interface | `patch_engine/formatting.py` | tests | T2.8 | no-op default and command-disabled policy | no-op | `ENABLE_PATCH_ENGINE` | no-op tests |

### E3: Repository Intelligence

| Task | Title | Files to Create | Files to Modify | Dependencies | Acceptance Criteria | Rollback | Flag | Tests |
|---|---|---|---|---|---|---|---|---|
| T3.1 | Create Index Manifest Models | `repository_intelligence/manifest.py` | tests | T1.1 | file hash/index manifest round-trip | current store mtime | none | model tests |
| T3.2 | Implement Index Manager Wrapper | `repository_intelligence/index_manager.py` | retrieval load path minimally | T3.1 | wraps existing `store.pkl` without output changes | direct `VectorStore.load` | `ENABLE_INDEX_MANAGER` | compatibility |
| T3.3 | Add Stale Detection | none | `index_manager.py` | T3.2 | changed file hash marks index stale | disable warning | `ENABLE_INDEX_MANAGER` | stale fixtures |
| T3.4 | Add Incremental Index Update Interface | none | `index_manager.py` | T3.3 | changed-file update API exists and can no-op safely | full rebuild | `ENABLE_INDEX_MANAGER` | contract tests |
| T3.5 | Create Hybrid Retrieval Provider | `retrieval/hybrid.py`, `retrieval/provider.py` | tests | T3.2 | combines lexical/vector candidates | vector-only | `ENABLE_HYBRID_RETRIEVAL` | ranking tests |
| T3.6 | Add Symbol Index Extractor | `retrieval/symbols.py` | tests | T3.2 | extracts Python functions/classes/imports | no symbol search | `ENABLE_SYMBOL_RETRIEVAL` | extractor tests |
| T3.7 | Add Repository Graph Models | `repository_intelligence/graph.py` | tests | T3.6 | nodes/edges serialize; no dangling edges | graph disabled | `ENABLE_GRAPH_RETRIEVAL` | graph tests |
| T3.8 | Add Import Graph Extractor | `repository_intelligence/extractors.py` | tests | T3.7 | Python import edges extracted | no import graph | `ENABLE_GRAPH_RETRIEVAL` | fixture tests |
| T3.9 | Add Graph Ranking | `repository_intelligence/ranking.py` | tests | T3.7, T3.8 | graph distance ranking with fallback | ignore graph score | `ENABLE_GRAPH_RETRIEVAL` | golden ranking |
| T3.10 | Add Retrieval Pipeline | `retrieval/pipeline.py` | `agent/capabilities.py` | T3.5, T3.9 | `cap_retrieve_context` unchanged externally | old `store.search` | `ENABLE_RETRIEVAL_PIPELINE` | compatibility/precision smoke |

### E4: Planner Stack & Tool Orchestration

| Task | Title | Files to Create | Files to Modify | Dependencies | Acceptance Criteria | Rollback | Flag | Tests |
|---|---|---|---|---|---|---|---|---|
| T4.1 | Create Planner Models | `agent/planning/models.py` | tests | T1.1 | `ExecutionPlan`, `Task`, `PlannerDecision` serialize | unused | none | model tests |
| T4.2 | Implement Goal Planner Stub | `agent/planning/goal_planner.py` | tests | T4.1 | prompt converts to goal object | old prompt direct | `ENABLE_PLANNER_STACK` | unit |
| T4.3 | Implement Task Decomposer | `agent/planning/decomposer.py` | tests | T4.2 | inspect/edit/test/review tasks for fixtures | old loop | `ENABLE_PLANNER_STACK` | golden DAG |
| T4.4 | Implement Execution Planner | `agent/planning/execution_planner.py` | tests | T4.3 | dependencies and candidate tool intents assigned | old loop | `ENABLE_PLANNER_STACK` | dependency tests |
| T4.5 | Implement Recovery Planner | `agent/planning/recovery_planner.py` | tests | T4.4 | failed tool/test maps to retry/replan/fail | stop on failure | `ENABLE_PLANNER_STACK` | failure-path |
| T4.6 | Implement Reflection Engine | `agent/planning/reflection.py` | tests | T4.4 | missing context and unsupported assumptions flagged | no-op | `ENABLE_PLANNER_STACK` | unit |
| T4.7 | Implement Verification Gate | `agent/planning/verification_gate.py` | tests | T4.4 | verification maps to complete/replan/fail | existing final answer | `ENABLE_PLANNER_STACK` | unit |
| T4.8 | Create Context Bundle Models | `agent/context/models.py` | tests | T1.1 | bundle items have token counts/provenance | old message list | none | model tests |
| T4.9 | Implement Context Packing | `agent/context/manager.py`, `agent/context/packing.py` | tests | T4.8, T3.10 | packs retrieval under token budget | old prompt assembly | `ENABLE_CONTEXT_MANAGER` | token tests |
| T4.10 | Implement Context Dedupe and Compression | `agent/context/compression.py` | tests | T4.9 | duplicates removed; oversized bundle compressed | no compression | `ENABLE_CONTEXT_MANAGER` | golden bundle |
| T4.11 | Create Tool Registry | `agent/tools/registry.py` | tests | existing capabilities | all current capabilities registered | current `TOOLS` | none | registry tests |
| T4.12 | Implement Capability Resolver and Selector | `agent/tools/resolver.py`, `agent/tools/selector.py` | tests | T4.11 | task intent maps to eligible ranked tools | direct tool calls | `ENABLE_TOOL_ORCHESTRATOR` | selector tests |
| T4.13 | Implement Sequential Scheduler and Executor | `agent/tools/scheduler.py`, `agent/tools/executor.py` | tests | T4.12 | selected tools return `ToolResult` | existing `call_tools` | `ENABLE_TOOL_ORCHESTRATOR` | contract tests |
| T4.14 | Implement Recovery Handler | `agent/tools/recovery.py` | tests | T4.13, T4.5 | retryable/fatal failures classified | no retry | `ENABLE_TOOL_ORCHESTRATOR` | failure classification |
| T4.15 | Wire Planner Stack Behind Flag | none | `agent/graph.py`, `agent/nodes.py` | T4.1-T4.14 | legacy graph default; planner graph works under flag | disable flag | `ENABLE_PLANNER_STACK` | integration smoke |

### E5: Memory & Continuous Learning

| Task | Title | Files to Create | Files to Modify | Dependencies | Acceptance Criteria | Rollback | Flag | Tests |
|---|---|---|---|---|---|---|---|---|
| T5.1 | Create Memory Models | `agent/memory/models.py` | tests | T1.1 | memories validate confidence/provenance/expiration | existing memory | none | model tests |
| T5.2 | Add Memory Store Compatibility Layer | `agent/memory/store.py` | existing memory path | T5.1 | existing `MemoryStore` behavior preserved | old `agent/memory.py` | `ENABLE_TYPED_MEMORY` | compatibility |
| T5.3 | Implement Memory Retriever | `agent/memory/retriever.py` | tests | T5.2 | query by type/scope/confidence | direct facts only | `ENABLE_TYPED_MEMORY` | retrieval tests |
| T5.4 | Implement Learning Candidate Models | `evaluation/failure_analysis.py` | tests | T5.1 | failure produces candidate with provenance | report only | `ENABLE_CONTINUOUS_LEARNING` | candidate tests |
| T5.5 | Implement Learning Validation | `agent/memory/validation.py` | tests | T5.4 | threshold rules accept/provisional/quarantine | disable writes | `ENABLE_CONTINUOUS_LEARNING` | threshold tests |
| T5.6 | Integrate Memory with Context Manager | none | `agent/context/manager.py` | T4.9, T5.3, T5.5 | only valid fresh memories packed | retrieval-only context | `ENABLE_CONTEXT_MANAGER`, `ENABLE_TYPED_MEMORY` | packing tests |

### E6: Verification, Testing & Sandbox

| Task | Title | Files to Create | Files to Modify | Dependencies | Acceptance Criteria | Rollback | Flag | Tests |
|---|---|---|---|---|---|---|---|---|
| T6.1 | Create Impact Analysis Models | `repository_intelligence/impact.py` | tests | T3.7, T2.6 | impact report model validates | no impact | `ENABLE_IMPACT_ANALYSIS` | model tests |
| T6.2 | Implement Basic Dependency Impact | none | `impact.py` | T6.1, T3.8 | changed file maps to import dependents | no impact gate | `ENABLE_IMPACT_ANALYSIS` | fixtures |
| T6.3 | Implement Test Selection | `verification/test_selection.py` | tests | T6.2 | predicts tests by path/import conventions | run all/default | `ENABLE_ADVANCED_VERIFICATION` | mapping fixtures |
| T6.4 | Create Verification Runner | `verification/runner.py` | tests | T6.3, T4.7 | selected tests return verification decision | current `run_tests` | `ENABLE_ADVANCED_VERIFICATION` | integration |
| T6.5 | Add Sandbox Replay Records | `sandbox/replay.py` | `sandbox/executor.py` | T2.4 | command/output/env metadata captured without secrets | no replay | `ENABLE_SANDBOX_REPLAY` | serialization |
| T6.6 | Add Sandbox Policy | `sandbox/policy.py` | executor | T6.5 | production mode blocks subprocess fallback | local default | `ENABLE_SANDBOX_POLICY` | policy tests |
| T6.7 | Add Coverage Hook Interface | `verification/coverage.py` | tests | T6.4 | no-op default; optional coverage report | no-op | `ENABLE_ADVANCED_VERIFICATION` | no-op tests |

### E7: MCP Platform

| Task | Title | Files to Create | Files to Modify | Dependencies | Acceptance Criteria | Rollback | Flag | Tests |
|---|---|---|---|---|---|---|---|---|
| T7.1 | Create Capability Contract Models | `capabilities/contracts.py` | tests | T4.11 | schema includes version, side effects, I/O metadata | old registry | none | contract tests |
| T7.2 | Create Internal Capability Registry Package | `capabilities/registry.py` | `agent/capabilities.py` minimally | T7.1 | current capabilities exposed through registry | old `CAPABILITIES` | `ENABLE_CAPABILITY_REGISTRY` | compatibility |
| T7.3 | Refactor MCP Server to Adapter | `mcp_tools/server.py`, `mcp_tools/repository.py`, `mcp_tools/historian.py` | `mcp_server.py` | T7.2 | old MCP commands still work | old server | `ENABLE_MCP_PLATFORM` | MCP smoke |
| T7.4 | Add Diagnostics MCP Tools | `mcp_tools/diagnostics.py` | tests | T7.3 | read-only diagnostics calls | omit tools | `ENABLE_MCP_PLATFORM` | read-only contract |

### E8: Productization

| Task | Title | Files to Create | Files to Modify | Dependencies | Acceptance Criteria | Rollback | Flag | Tests |
|---|---|---|---|---|---|---|---|---|
| T8.1 | Create Approval Models and Policy | `policy/approval.py` | tests | T1.1 | risky action maps to approval requirement | report-only deny | `ENABLE_APPROVAL_ENGINE` | policy matrix |
| T8.2 | Integrate Approval with Tool Selector | none | `agent/tools/selector.py`, scheduler | T8.1, T4.12 | risky tools request approval before execution | ignore policy when flag off | `ENABLE_APPROVAL_ENGINE` | blocking tests |
| T8.3 | Add Approval UI | none | `ui/app.py` | T8.2 | pending approvals visible/resolvable | CLI/log-only | `ENABLE_APPROVAL_ENGINE` | UI data tests |
| T8.4 | Add Metrics Dashboard | `observability/metrics.py` | `ui/app.py` | E1-E6 telemetry | planner/tool/retrieval/cost metrics visible | hide dashboard | `ENABLE_METRICS_DASHBOARD` | aggregation tests |
| T8.5 | Add Audit Event Storage Hook | `enterprise/audit.py` | tests | T8.1, events | approval/policy actions persisted | event-only audit | `ENABLE_AUDIT_LOG` | audit tests |
| T8.6 | Add Release Config Validation | `policy/config.py` | `config.py` | all flags | invalid production config fails early | warning-only | none | config tests |

## 4. Task Dependency Graph

```text
T1.1 Run Models
  -> T1.2 State Machine
  -> T1.3 Storage
  -> T1.4 Checkpoints
  -> T1.5 Run Manager
  -> T1.9 Run UI

T1.1 -> T1.6 Budget -> T1.7 Budget Wiring -> T1.8 Model Router

T1.1 -> T2.1 Workspace State
  -> T2.2 Workspace Manager
  -> T2.3 Locks
  -> T2.4 Snapshots
  -> T2.5 Rollback
  -> T2.6 Patch Models
  -> T2.7 Text Strategy
  -> T2.8 Patch Engine
  -> T2.9 Validation
  -> T2.10 write_and_test Adapter

T1.1 -> T3.1 Manifest
  -> T3.2 Index Manager
  -> T3.3 Stale Detection
  -> T3.4 Incremental Interface
  -> T3.5 Hybrid Retrieval
  -> T3.10 Retrieval Pipeline

T3.2 -> T3.6 Symbol Index -> T3.7 Graph Models -> T3.8 Import Graph -> T3.9 Graph Ranking -> T3.10

T1.1 -> T4.1 Planner Models
  -> T4.2 Goal Planner
  -> T4.3 Decomposer
  -> T4.4 Execution Planner
  -> T4.5 Recovery Planner
  -> T4.6 Reflection
  -> T4.7 Verification Gate

T4.8 Context Models -> T4.9 Context Packing -> T4.10 Compression
T3.10 -> T4.9

T4.11 Tool Registry -> T4.12 Resolver/Selector -> T4.13 Scheduler/Executor -> T4.14 Recovery -> T4.15 Planner Wiring

T5.1 Memory Models -> T5.2 Store -> T5.3 Retriever -> T5.6 Context Memory
T5.4 Learning Candidates -> T5.5 Validation -> T5.6

T3.7 + T2.6 -> T6.1 Impact Models -> T6.2 Dependency Impact -> T6.3 Test Selection -> T6.4 Verification Runner
T2.4 -> T6.5 Sandbox Replay -> T6.6 Sandbox Policy

T4.11 -> T7.1 Contracts -> T7.2 Capability Registry -> T7.3 MCP Adapter -> T7.4 Diagnostics

T8.1 Approval -> T8.2 Tool Selector Integration -> T8.3 UI
```

## 5. Implementation Order

Priority legend: P0 critical, P1 high, P2 normal.

| Task | Priority | Critical Path | Can Run in Parallel | Blocked By | Estimated Duration |
|---|---|---:|---:|---|---:|
| T1.1 | P0 | yes | no | none | 6h |
| T1.2 | P0 | yes | no | T1.1 | 6h |
| T1.3 | P0 | yes | yes | T1.1 | 6h |
| T1.4 | P0 | yes | no | T1.2, T1.3 | 8h |
| T1.5 | P0 | yes | no | T1.4 | 8h |
| T1.6 | P1 | yes | yes | T1.1 | 6h |
| T1.7 | P1 | yes | yes | T1.6 | 6h |
| T1.8 | P1 | yes | yes | T1.6 | 6h |
| T1.9 | P2 | no | yes | T1.5 | 6h |
| T2.1-T2.5 | P0 | yes | partial | T1.1 | 30h |
| T2.6-T2.10 | P0 | yes | partial | T2.5 | 36h |
| T2.11-T2.13 | P2 | no | yes | T2.8 | 18h |
| T3.1-T3.4 | P0 | yes | partial | T1.1 | 26h |
| T3.5, T3.6 | P1 | yes | yes | T3.2 | 14h |
| T3.7-T3.10 | P1 | yes | partial | T3.6 | 30h |
| T4.1-T4.7 | P0 | yes | partial | T1.5 | 48h |
| T4.8-T4.10 | P0 | yes | partial | T3.10 | 22h |
| T4.11-T4.15 | P0 | yes | partial | T1.5 | 38h |
| T5.1-T5.6 | P1 | no | yes | T1.1, T4.9 | 36h |
| T6.1-T6.7 | P1 | no | partial | E2, E3, E4 | 42h |
| T7.1-T7.4 | P2 | no | yes | T4.11 | 24h |
| T8.1-T8.6 | P2 | no | partial | E1, E4 | 36h |

## 6. Pull Request Plan

| PR | Goal | Files Touched | Expected Size | Merge Criteria | Rollback |
|---|---|---|---|---|---|
| PR1 | Run models + state machine | `agent/run_manager/models.py`, `state_machine.py`, tests | S | transition tests pass | remove unused module |
| PR2 | Run storage + checkpoints | run manager storage/checkpoints | M | checkpoint roundtrip | disable checkpoints |
| PR3 | Run Manager core | run manager, event hooks | M | lifecycle integration tests | flag off |
| PR4 | Budget + Model Router foundation | `policy/budget.py`, `models/*`, `agent/nodes.py` | M | old model calls pass | flag off |
| PR5 | Workspace state/locks | `agent/workspace/*` | M | path/lock tests | flag off |
| PR6 | Snapshots/rollback | workspace snapshots | M | rollback fixture pass | fallback backups |
| PR7 | Patch models + text engine | `patch_engine/*` | M | golden diffs | flag off |
| PR8 | Patch validation + capability adapter | patch engine + `agent/capabilities.py` | M | `write_and_test` compatibility | flag off |
| PR9 | Index Manager manifest/stale | `repository_intelligence/*` | M | stale tests | old store load |
| PR10 | Hybrid + symbol retrieval | retrieval providers | M | retrieval tests | flags off |
| PR11 | Repo graph + ranking | repository graph/ranking | L | graph golden tests | graph off |
| PR12 | Retrieval pipeline adapter | `retrieval/pipeline.py`, capabilities | M | existing retrieve output | flag off |
| PR13 | Planner models + goal/decomposer | planning modules | M | golden DAG tests | flag off |
| PR14 | Execution/recovery/reflection/verification planners | planning modules | L | failure tests | flag off |
| PR15 | Context Manager | `agent/context/*` | L | token/golden tests | old prompts |
| PR16 | Tool registry/resolver/selector | `agent/tools/*` | M | registry contract | old tools |
| PR17 | Scheduler/executor/recovery | tools modules, nodes | L | tool integration | old `call_tools` |
| PR18 | Planner wiring | graph/nodes | M | legacy and planner smoke | flag off |
| PR19 | Typed memory | memory modules | M | compatibility tests | old memory |
| PR20 | Learning validation | memory/evaluation | M | threshold tests | disable writes |
| PR21 | Impact + test selection | repo intelligence/verification | L | fixture tests | flag off |
| PR22 | Verification runner + sandbox replay/policy | verification/sandbox | L | replay/policy tests | flag off |
| PR23 | Capability contracts | capabilities package | M | contract tests | old registry |
| PR24 | MCP adapter refactor | mcp_tools, `mcp_server.py` | M | MCP compatibility | old server |
| PR25 | Approval engine + selector integration | policy/tools | M | approval tests | flag off |
| PR26 | UI approvals + metrics | ui/observability | L | UI data tests | hide panels |
| PR27 | Release hardening | config/docs/tests | M | release checklist green | warning-only |

Review checklist for every PR:

- Boundary ownership is correct.
- Feature flag is present where needed.
- Compatibility tests are included.
- Events, logging, and redaction are considered.
- Failure-path tests are included.
- Rollback path is clear.

## 7. Test Plan by Feature

| Feature | Unit | Integration | Golden | Regression | Benchmark | Failure Path |
|---|---|---|---|---|---|---|
| Run Manager | state/model | lifecycle/checkpoint | state traces | resume bugs | latency | invalid transition |
| Budget/Router | policy | model-call budget | route decisions | cost regressions | cost/task | fallback |
| Workspace | locks/state | snapshot rollback | file hash | path bugs | snapshot time | corruption |
| Patch Engine | strategy | write/test | diffs | patch bugs | validation time | conflict |
| Index Manager | manifest | stale/update | manifest | stale bugs | index latency | missing index |
| Retrieval | scoring | pipeline | ranking | relevance bugs | precision@k | provider failure |
| Planner | components | full plan | DAG | loop bugs | completion rate | failed task |
| Context | packing | planner use | bundle | prompt bugs | token efficiency | overflow |
| Tools | selector | scheduler/executor | invocation trace | tool crash | success rate | retry/fallback |
| Memory | validation | context pack | records | pollution bugs | hit rate | stale/conflict |
| Verification | selector | sandbox/test | reports | false pass/fail | accuracy | flaky/timeout |
| MCP | schema | server smoke | responses | compatibility | latency | bad args |
| Approval | policy | tool blocking | request record | bypass bugs | approval rate | denial/timeout |
| UI/Metrics | data shape | smoke | snapshots optional | display bugs | load time | missing data |

## 8. Feature Flags

| Flag | Purpose | Initial Default | Rollout |
|---|---|---:|---|
| `ENABLE_RUN_MANAGER` | Durable run lifecycle | off | tests -> local -> default |
| `ENABLE_MODEL_ROUTER` | Model routing | off | report-only -> default |
| `ENABLE_WORKSPACE_MANAGER` | Centralized workspace state | off | tests -> local |
| `ENABLE_PATCH_ENGINE` | Patch engine path | off | text strategy only -> more strategies |
| `ENABLE_INDEX_MANAGER` | Index freshness/versioning | off | report stale -> enforce |
| `ENABLE_HYBRID_RETRIEVAL` | Lexical + vector search | off | compare -> default |
| `ENABLE_SYMBOL_RETRIEVAL` | Symbol search | off | local -> default |
| `ENABLE_GRAPH_RETRIEVAL` | Graph ranking | off | diagnostics -> ranking |
| `ENABLE_RETRIEVAL_PIPELINE` | New retrieval pipeline | off | shadow -> default |
| `ENABLE_PLANNER_STACK` | Planner DAG mode | off | smoke -> selected tasks |
| `ENABLE_CONTEXT_MANAGER` | Context packing | off | shadow bundles -> default |
| `ENABLE_TOOL_ORCHESTRATOR` | Registry/scheduler execution | off | sequential -> default |
| `ENABLE_TYPED_MEMORY` | Typed memory records | off | dual-write -> read |
| `ENABLE_CONTINUOUS_LEARNING` | Learning writes | off | quarantine-only -> provisional |
| `ENABLE_IMPACT_ANALYSIS` | Impact report | off | report-only |
| `ENABLE_ADVANCED_VERIFICATION` | Selected/coverage/flaky verification | off | targeted tasks |
| `ENABLE_SANDBOX_REPLAY` | Replay records | off | local -> default |
| `ENABLE_SANDBOX_POLICY` | Production sandbox enforcement | off local, on prod | prod only |
| `ENABLE_CAPABILITY_REGISTRY` | Internal registry | off | compatibility shadow |
| `ENABLE_MCP_PLATFORM` | Modular MCP | off | old + new smoke |
| `ENABLE_APPROVAL_ENGINE` | Approval gates | off local, on hosted | report-only -> enforce |
| `ENABLE_METRICS_DASHBOARD` | UI metrics | off | internal |
| `ENABLE_AUDIT_LOG` | Audit persistence | off | hosted |

Rollout order: Run -> Workspace/Patch -> Index/Retrieval -> Planner/Context/Tools -> Memory/Learning -> Verification -> MCP -> Approval/Productization.

## 9. Implementation Risks

| Epic | Technical Risks | Integration Risks | Testing Risks | Migration Risks | Rollback |
|---|---|---|---|---|---|
| E1 | state model too rigid | graph wiring | resume hard to test | run storage schema | flag off, legacy graph |
| E2 | patch corruption | capability adapter | rollback edge cases | workspace metadata | old patcher |
| E3 | stale/slow index | retrieval output drift | ranking nondeterminism | manifest mismatch | old vector store |
| E4 | planner loops | tool scheduler conflict | many failure paths | state format changes | old model/tool loop |
| E5 | memory pollution | context contamination | confidence calibration | memory table migration | disable learning/typed reads |
| E6 | slow verification | sandbox/test runner | flaky tests | replay records | pytest-only |
| E7 | MCP breakage | adapter mismatch | client testing | tool schema version | old `mcp_server.py` |
| E8 | overblocking approvals | UI/state sync | policy matrix gaps | hosted config | local mode/report-only |

## 10. Definition of Done

### Per Feature

- Public interfaces are documented.
- Canonical models are versioned.
- Feature flag is added if execution behavior changes.
- Unit tests and failure-path tests pass.
- Compatibility path is tested.
- Events are emitted where applicable.
- Logs contain run/correlation IDs where applicable.
- Rollback plan is verified.

### Measurable Criteria

| Feature Area | Done Metric |
|---|---|
| State Machine | 100% valid/invalid transitions tested |
| Run Manager | resume from checkpoint works in integration test |
| Patch Engine | golden diffs pass; rollback fixture restores exactly |
| Retrieval | precision@5 no worse than baseline, ideally improved |
| Index Manager | stale detection reliable in fixture |
| Planner | golden DAGs pass; loop guard tested |
| Tool Orchestrator | stable tool success >= baseline |
| Context Manager | token budget enforced |
| Memory | bad lessons quarantined |
| Verification | targeted test selection produces deterministic report |
| MCP | old tool names pass smoke tests |
| Approval | bypass tests fail closed |
| UI | panels hide cleanly when flags disabled |

## 11. Parallelization Plan

### Must Remain Sequential

```text
Run Models -> State Machine -> Checkpoints -> Run Manager
Workspace State -> Snapshots -> Patch Engine Adapter
Index Manifest -> Index Manager -> Retrieval Pipeline
Planner Models -> Decomposer -> Execution Planner -> Planner Wiring
Tool Registry -> Selector -> Scheduler/Executor
```

### Can Run in Parallel

- Budget Manager and Run Storage after Run Models.
- Model Router and Run UI after Run Manager foundation.
- Workspace locks and snapshot model after Workspace State.
- Hybrid retrieval and Symbol Index after Index Manager wrapper.
- Planner components and Tool Registry after Run Manager.
- Memory models and Index Manager after Run Models.
- MCP contracts after Tool Registry.
- Metrics dashboard after telemetry shape stabilizes.

### Requires Coordination

- `agent/capabilities.py`: Patch adapter, retrieval adapter, capability registry.
- `agent/nodes.py` / `agent/graph.py`: Run Manager, Model Router, Planner Stack, Tool Orchestrator.
- `ui/app.py`: Run UI, approval UI, metrics.
- Event schema changes: all emitting subsystems.
- Config flags: avoid duplicate environment names.

## 12. AI Coding Agent Execution Plan

Recommended defaults:

- **Codex:** repo-wide refactors, tests, Python module implementation.
- **Claude Code:** planning-heavy subsystem implementation, complex integration, docs.
- **Cursor Agent:** UI and local multi-file edits with human supervision.
- **OpenHands:** sandbox/test/evaluation workflows where terminal iteration is useful.
- **Manual review required:** all PRs touching Run Manager, Workspace/Patch, Approval, Sandbox, MCP contracts, and storage migrations.

| Task Group | Recommended Agent | Manual Review | Expected Context Size | Complexity |
|---|---|---:|---|---|
| T1.1-T1.4 Run models/state/checkpoints | Codex | yes | medium | medium |
| T1.5 Run Manager | Claude Code/Codex | yes | large | high |
| T1.6-T1.8 Budget/Router | Codex | yes | medium | medium |
| T1.9 UI status | Cursor Agent | yes | medium | medium |
| T2.1-T2.5 Workspace/snapshots | Codex | yes | large | high |
| T2.6-T2.13 Patch Engine | Claude Code/Codex | yes | large | high |
| T3.1-T3.4 Index Manager | Codex | yes | medium | medium |
| T3.5-T3.10 Retrieval/graph | Claude Code/Codex | yes | large | high |
| T4.1-T4.7 Planner Stack | Claude Code | yes | large | high |
| T4.8-T4.10 Context Manager | Claude Code | yes | large | high |
| T4.11-T4.15 Tools | Codex | yes | large | high |
| T5.1-T5.6 Memory/Learning | Codex | yes | medium | medium |
| T6.1-T6.7 Verification/Sandbox | OpenHands/Codex | yes | large | high |
| T7.1-T7.4 MCP | Codex | yes | medium | medium |
| T8.1-T8.3 Approval | Claude Code/Codex | yes | medium | high |
| T8.4 UI Metrics | Cursor Agent | yes | medium | medium |
| T8.5-T8.6 Audit/Config | Codex | yes | medium | medium |

For each AI-agent task:

- Provide only the relevant approved spec section and files.
- Require tests in the same PR.
- Require no architecture changes.
- Require final summary with compatibility and rollback notes.
