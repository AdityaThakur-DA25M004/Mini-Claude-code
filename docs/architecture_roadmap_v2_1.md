# Architecture Roadmap V2.1

## Executive Summary

Version 2.1 is the approved roadmap for evolving this project into a state-of-the-art autonomous coding agent while preserving the existing LangGraph-centered architecture and backward compatibility.

The roadmap is organized around durable platform components:

- Run Manager
- Workspace Manager
- Patch Engine
- Planner Stack
- Context Manager
- Tool Orchestration
- Repository Intelligence and Index Manager
- Memory and Continuous Learning
- Verification and Sandbox Maturity
- MCP Platform
- Productization and Enterprise Readiness

The design remains evolutionary. Existing `agent.capabilities`, MCP tool names, UI flows, and current LangGraph behavior remain compatible while new paths are introduced behind feature flags.

## Architecture Baseline

The current project already has:

- LangGraph workflow
- RAG pipeline
- FAISS vector store
- MCP server support
- Streamlit frontend
- Prompt versioning
- Sandbox execution
- Development historian
- Evaluation framework
- Test generation
- Code review
- GitHub integration
- Cost tracking
- Modular backend

The architecture is stable and backend-compatible. V2.1 adds production-grade orchestration, safety, observability, and extensibility without rewriting the system.

## Core Architecture

```text
Clients
  - Streamlit
  - CLI
  - MCP clients
        |
Adapters
  - UI Adapter
  - CLI Adapter
  - MCP Adapter
        |
Internal Capability Registry
        |
Run Manager
  - State Machine
  - Checkpoints
  - Pause/Resume
  - Cancellation
  - Progress
        |
Planner Stack
  - Goal Planner
  - Task Decomposer
  - Execution Planner
  - Recovery Planner
  - Reflection Engine
  - Verification Gate
        |
Context Manager
  - Prompt Assembly
  - Retrieval Packing
  - Memory Packing
  - Token Budgeting
        |
Policy Layer
  - Approval Engine
  - Cost & Budget Manager
  - Model Router
        |
Tool Orchestration
  - Tool Registry
  - Capability Resolver
  - Tool Selector
  - Execution Scheduler
  - Tool Executor
  - Recovery Handler
        |
Execution Layer
  - Workspace Manager
  - Patch Engine
      - AST/Text/Regex/Rename/Refactor/Multi-file Strategies
  - Sandbox
  - Test Runner
        |
Knowledge Layer
  - Repository Intelligence
  - Index Manager
  - Hybrid Retrieval
  - Symbol/Import/Call Graphs
  - Impact Analysis
  - Structured Memory
        |
Learning and Observation
  - Event Bus
  - Historian
  - Telemetry
  - Evaluation Feedback Loop
```

## Major Milestones

### Milestone 1: Execution Foundation

Objective: introduce durable execution without changing existing behavior.

Includes:

- Run Manager
- Run IDs and checkpoints
- Basic pause/resume/cancel state
- Cost & Budget Manager foundation
- Model Router foundation
- Early UI run/planner visualization
- Event emission for run lifecycle

### Milestone 2: Workspace and Patch Reliability

Objective: make edits safe, inspectable, and reversible.

Includes:

- Workspace Manager
- Patch Engine
- Patch queue
- Dirty/open file tracking
- AST-aware edit interface
- Diff validation
- Formatting/linting hooks
- Snapshot rollback
- Replay metadata

### Milestone 3: Repository Intelligence and Retrieval

Objective: build a shared repository intelligence layer.

Includes:

- Hybrid retrieval
- Symbol retrieval
- AST metadata
- Repository graph
- Import graph
- Call graph
- Repository map
- Graph-aware ranking
- Retrieval confidence
- Incremental indexing
- Index Manager

Ranking signals include repository graph ranking, call graph distance, import graph distance, git history weighting, ownership metadata, change frequency, dependency criticality, and architectural layer awareness.

### Milestone 4: Planner Stack and Tool Orchestration

Objective: replace flat tool loops with structured plan execution.

Includes:

- Goal Planner
- Task Decomposer
- Execution Planner
- Recovery Planner
- Reflection Engine
- Verification Gate
- Tool Registry
- Capability Resolver
- Tool Selector
- Execution Scheduler
- Tool Executor
- Recovery Handler
- Context Manager

### Milestone 5: Memory and Continuous Learning

Objective: convert experience into future improvements.

Memory types:

- Episodic Memory
- Semantic Memory
- User Memory
- Repository Memory
- Architecture Memory
- Design Decision Memory
- Bug Memory
- Tool Memory
- Execution Memory
- Review Memory
- Failure Memory
- Repository Convention Memory

Learning loop:

```text
Evaluation
   ↓
Failure Analysis
   ↓
Memory Updates
   ↓
Retrieval Improvements
   ↓
Planner Improvements
   ↓
Future Execution
```

### Milestone 6: Verification, Testing, and Sandbox Maturity

Objective: improve confidence before final answers.

Includes:

- API break detection
- Dependency impact
- Test prediction
- Coverage-guided test generation
- Regression tests from bug memory
- Property testing
- Optional mutation testing
- Flaky detection
- Deterministic replay
- Production sandbox policy

### Milestone 7: MCP and External Capability Platform

Objective: separate internal registry from external MCP interface.

Includes:

- Tool contracts
- Versioning
- Discovery
- Side-effect metadata
- Repository MCP
- Historian MCP
- Workspace/Patch MCP
- Testing MCP
- Read-only diagnostics MCP

Existing MCP tool names remain compatible.

### Milestone 8: Productization and Enterprise Readiness

Objective: prepare for team usage and hosted operation.

Includes:

- Auth
- RBAC
- Audit logs
- Workspace isolation
- Multi-repository workspaces
- Team collaboration
- Approval UI
- Cost dashboards
- Retrieval diagnostics
- Planner graph
- Diff explorer
- Token visualization

## Dependency Graph

```text
Milestone 1: Execution Foundation
  -> Milestone 2: Workspace and Patch Reliability
  -> Milestone 4: Planner Stack and Tool Orchestration
  -> Milestone 8: Productization

Milestone 2: Workspace and Patch Reliability
  -> Milestone 6: Verification, Testing, Sandbox Maturity

Milestone 3: Repository Intelligence and Retrieval
  -> Milestone 4: Planner Stack and Tool Orchestration
  -> Milestone 5: Memory and Continuous Learning
  -> Milestone 6: Verification, Testing

Milestone 4: Planner Stack and Tool Orchestration
  -> Milestone 5: Memory and Continuous Learning
  -> Milestone 6: Verification
  -> Milestone 7: MCP Platform

Milestone 5: Memory and Continuous Learning
  -> Milestone 6: Verification
  -> Milestone 8: Productization

Milestone 7: MCP Platform
  -> Milestone 8: Productization
```

## Timeline

| Milestone | Duration |
|---|---:|
| 1. Execution Foundation | 2-3 weeks |
| 2. Workspace and Patch Reliability | 3-4 weeks |
| 3. Repository Intelligence and Retrieval | 4-5 weeks |
| 4. Planner Stack and Tool Orchestration | 4-5 weeks |
| 5. Memory and Continuous Learning | 3-4 weeks |
| 6. Verification, Testing, Sandbox Maturity | 4-5 weeks |
| 7. MCP and External Capability Platform | 2-3 weeks |
| 8. Productization and Enterprise Readiness | 4-6 weeks |

Total estimated delivery: 26-35 weeks.

## Compatibility Guarantees

- Preserve `agent.capabilities` as the backward-compatible internal boundary.
- Keep current LangGraph flow as fallback.
- Add new return fields additively.
- Preserve existing MCP tool names.
- Introduce execution changes behind feature flags.
- Historian remains event-subscribed only.
- Local mode remains permissive; hosted mode can enforce stricter approval/RBAC policies.

