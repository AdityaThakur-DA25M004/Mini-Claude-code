# Frontend Plan — Mini Claude Code Control Center

**Theme:** depth over breadth. Take the existing 38KB monolithic `ui/app.py` and
turn it into a modular, multi-page Streamlit app that (a) exposes every feature —
including the currently-hidden V2.1 subsystems — and (b) decouples presentation
from logic so the UI is maintainable.

**Stack decision:** stay Python-only Streamlit. Use Streamlit's native `pages/`
multipage feature + a `ui/components/` and `ui/services/` layer. No new
API/runtime. All V2.1 flags stay default-off; the UI only reads/toggles them
per-session (never writes `.env`).

---

## Guiding architecture

```
ui/
  app.py                 # thin entrypoint: page config, sidebar, session bootstrap
  state.py               # session_state keys, flag snapshot, project-root discovery
  services/              # UI-facing wrappers over existing modules (NO logic here)
    agent_service.py     # wraps graph.invoke + run_manager bracket (extracted from _run_chat_turn)
    retrieval_service.py # wraps retrieval/store + _retrieve_context
    review_service.py    # wraps review/reviewer + test_generator
    eval_service.py      # wraps evals/ (HumanEval) AND evaluation/ (agent-task suite)
    run_service.py       # wraps agent/run_manager (list/load/pause/resume/cancel/checkpoints)
    flags_service.py     # read current settings + per-session override layer
  components/            # reusable render helpers (metrics, diff viewer, event timeline, flag toggles)
  pages/                 # one file per feature surface (Streamlit auto-nav)
    1_Chat.py
    2_Repository.py
    3_Review.py
    4_Evals.py
    5_Runs.py
    6_Files.py
    7_PR_Bot.py
    8_Historian.py
    9_Pipeline.py        # NEW — V2.1 subsystem control + observability
    10_Run_Manager.py    # NEW — durable run lifecycle dashboard
    11_Agent_Evals.py    # NEW — evaluation/ agent-task suite
```

**Key abstraction rule:** pages import only from `ui/services/*` and
`ui/components/*`, never directly from `agent/`, `evaluation/`, etc. This is the
"abstraction" win — swapping the backend later (e.g. to a FastAPI layer) touches
only `services/`.

---

## Phase 0 — Extract without changing behavior (safety net first)

1. Split `app.py` into the skeleton above. Move each existing tab body into its
   `pages/N_*.py` file **verbatim**, wrapping shared helpers (`_content`,
   `_normalize_role`, `_retrieve_context`, `_run_chat_turn`, `_find_project_root`)
   into `services/` / `components/`.
2. Preserve the sidebar (Session ID, model/prompt captions, index status) in
   `app.py`.
3. **Acceptance:** every existing tab works identically; screenshots match. This
   phase is pure refactor — no new features — so it's independently shippable and
   low-risk.

## Phase 1 — Pipeline page (surface the 6 V2.1 subsystems)

The big gap: today these are invisible unless you edit `.env`. New `9_Pipeline.py`:

- **Flag panel** (`flags_service`): a toggle for each of the 6 flags —
  `enable_run_manager`, `enable_context_manager`, `enable_planner_stack` (with the
  "requires Run Manager" dependency enforced in the UI),
  `enable_repository_intelligence`, `enable_incremental_indexing`,
  `enable_tool_orchestrator`. Toggles apply to a **per-session override** object
  passed into `agent_service`, so Chat runs reflect them live without mutating
  `.env` or global `settings`. Show a clear "session override vs. .env default"
  indicator.
- **Live observability** (reads the existing Historian EventBus — the V2.1
  subsystems already emit events):
  - Planner Stack → render the numbered execution plan appended to the prompt.
  - Repository Intelligence → render the per-file public-symbol map.
  - Context Manager → show token budget usage / assembled-prompt breakdown.
  - Tool Orchestrator → show tool selection/scheduling/recovery decisions.
- A "Run a probe turn" box so users can type a prompt and watch each enabled stage
  light up.

> Implementation note: pass the session flag snapshot down through `agent_service`
> rather than reading `settings.*` inside `_run_chat_turn`. This is the one
> behavior-touching change and must keep the flags-off path byte-identical.

## Phase 2 — Run Manager dashboard (`10_Run_Manager.py`)

Backed by `run_service` over `agent/run_manager` (`SQLiteRunStore` at
`.cache/run_manager.db`):

- **Runs table:** run_id, goal, state, created/updated, cost/budget. Filter by
  state.
- **Run detail:** state-machine lifecycle as a visual timeline (Pending →
  Planning → … → Completed/Failed/Cancelled), checkpoint list, budget breakdown,
  failure reason.
- **Lifecycle actions:** Pause / Resume / Cancel buttons wired to
  `RunManager.pause/resume/cancel` (guarded by `assert_transition` so illegal
  actions are disabled, not errored).
- **Restart-durability demo:** shows runs persist across process restart — a
  strong portfolio talking point.

## Phase 3 — Agent-task eval suite UI (`11_Agent_Evals.py`)

Backed by `eval_service` over `evaluation/runner.py` (distinct from the HumanEval
`Evals` tab):

- **Task browser:** list tasks by category (`bug_fix`, `refactor`,
  `rename_class`, `generate_tests`, `documentation`, `review`) via `list_task_ids`
  / `load_all_tasks`.
- **Run controls:** budget cap (`--budget`), repeat count, single-task or
  full-suite. Guard against live spend — show remaining budget from
  `PricingCalculator` and require an explicit confirm before any paid run.
- **Results:** per-category pass-rate table + the 5-stage `PipelineScores`
  breakdown, reading `runs/aggregate.json` (the `--report-aggregate` output) and
  per-run trace dirs.
- Read-only "browse past runs" mode that needs no API spend (works offline).

## Phase 4 — Polish & consistency

- Shared `components/`: unified diff viewer, event-timeline widget, cost/latency
  metric row, flag-badge — reused across Chat, Files, Historian, Pipeline.
- Sidebar upgrade: global cost-this-session meter, active-flag badges,
  budget-remaining indicator.
- Help page rewrite to document the 3 new pages.

---

## Verification per phase

- Phase 0: manual parity check of all existing tabs + `pytest -q` still green (no
  logic touched).
- Phase 1: flags-off probe turn is byte-identical to current Chat; flags-on shows
  stage output. Add a UI-service unit test that the session-override path with all
  flags off produces the same enriched prompt as today.
- Phase 2/3: offline-safe (browsing persisted runs/DB needs no API key); paid
  actions gated behind explicit confirm.
- Keep all three CI gates green (ruff, mypy — note
  `evaluation/tasks/*/repository/` stays excluded, pytest).

## Constraints honored

- `.env` / `ANTHROPIC_API_KEY` never read into the UI or written back; flag
  toggles are session-only.
- `PROTECTED_NAMES` respected — the Files page keeps its existing patcher guard.
- Backward compatibility: all flags default-off; flags-off path unchanged. No
  commit/push without explicit request.

---

**Suggested first step:** Phase 0 (the pure, low-risk refactor) — it delivers the
"abstraction" improvement immediately and de-risks everything after it.
