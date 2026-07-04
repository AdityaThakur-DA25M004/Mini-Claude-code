# Gap Remediation Plan — Mini Claude Code

**Status:** in progress · **Date:** 2026-07-04 · **Owner:** maintainer

## Execution status (2026-07-04)

| Item | State | Notes |
|------|-------|-------|
| 0.1 artifact churn | ✅ done | `.gitignore` already covered `runs/`, `evaluation/tasks/**/repository/`; added `workspace/`, `workspace_demo/`. |
| 0.2 stray scripts | ✅ done | `check_key.py` → `scripts/`; removed tracked `workspace_demo/` sample (UI auto-creates the dir). |
| 1.1 HumanEval claim | ✅ done | `leaderboard.json` is a placeholder (pass@1=0.0); README no longer quotes "71% / 12pp" and now flags numbers as needing a live run. |
| 1.2 eval headline | ✅ code done | `evaluation.report.aggregate_report` + `runner --report-aggregate` (per-category pass-rate table → `runs/aggregate.json`), tested offline. **Populating the baseline needs a paid live run.** |
| 1.3 reconcile evals | ✅ done | README "Evaluation" section explains the two systems. |
| 2.1 phase transitions | ✅ done | `agent/run_manager/active_run.py` + `nodes.call_tools` report real tool activity; `ToolAwareExecutionStrategy` drives Planning→Editing→Testing at real boundaries. |
| 2.2 verify cycle | ✅ done | Strategy finalises Verifying→Completed vs Failed from recorded `write_and_test`/`run_tests` verdict; covered by `tests/test_run_manager_phases.py`. |
| 3.1 default-on subsystem | ⏸ blocked | Guardrail requires an eval delta to justify a default flip; that needs a paid live run. Left default-off. |
| 4.1 widen mypy | ⏳ verifying | Adding `evaluation config.py main.py` to the gate. |
| 4.2 badge URLs | ✅ done | Removed dead `OWNER/REPO` Actions badges (no remote configured); kept static badges + a note to restore on publish. |

---


This plan converts the project from *broad-but-shallow* ("I built many subsystems")
into *measurably-better* ("I built a demonstrably better agent"). The theme is
**depth over breadth**: make existing subsystems load-bearing and prove their value
with the eval framework, rather than adding new features.

Each work item lists: **Why**, **What**, **Files**, **Acceptance**. Items are ordered
so that credibility-critical, low-risk work ships first.

---

## Guardrails (apply to every item)

- **Backward compatibility is mandatory.** The base agent path (all V2.1 flags off)
  must stay byte-identical unless an item *explicitly* changes a default — and any
  default flip must be justified by an eval delta.
- **Green gates stay green.** `ruff check .`, `mypy` (current target), and the full
  `pytest` suite (867 passing / 1 skipped) must pass after every item.
- **Never touch protected files** (`patcher.PROTECTED_NAMES`: `.env`, `id_rsa`,
  `credentials`, `.git`). `.env` holds `ANTHROPIC_API_KEY` and is gitignored.
- Commit per item with a scoped message; do not bundle unrelated changes.

---

## Priority 0 — Repository hygiene (fast, unblocks a clean review)

### 0.1 Stop tracking run/artifact churn
- **Why:** Thousands of `runs/*` dirs and `evaluation/tasks/**/repository/` working
  copies are noise that swamps `git status` and any PR diff.
- **What:** Ensure `runs/`, `evaluation/tasks/**/repository/`, `workspace/`,
  `workspace_demo/`, `.cache/`, `repo_index/`, and stray `__pycache__/` are gitignored;
  `git rm -r --cached` anything already tracked. Keep one small committed sample run
  under `docs/` or `evals/results/` for illustration.
- **Files:** `.gitignore`, tracked artifact dirs.
- **Acceptance:** `git status` shows only intentional source; clone + test still green.

### 0.2 Remove/clarify one-off scripts
- **Why:** `check_key.py` at repo root and `workspace_demo/` read as scratch.
- **What:** Move `check_key.py` under `scripts/` (or delete if superseded), delete
  `workspace_demo/` if it's a leftover.
- **Files:** `check_key.py`, `scripts/`, `workspace_demo/`.
- **Acceptance:** Root contains only project-level entry points; nothing imports the
  moved/removed files (grep clean).

---

## Priority 1 — Credibility of the numbers (highest reviewer impact)

### 1.1 Verify or soften the HumanEval headline
- **Why:** README claims "71% HumanEval pass@1, 12pp above GPT-4-turbo." A reviewer
  will try to reproduce it. If it isn't reproducible from committed data, it's a risk.
- **What:** Re-run `evals/humaneval_runner.py` on a fixed problem subset with a pinned
  model; confirm `evals/leaderboard.json` backs the claim. If not reproducible, restate
  as "N/N problems on <date>, model <id>" with the committed leaderboard as evidence,
  or remove the specific percentage.
- **Files:** `README.md`, `evals/leaderboard.json`, `evals/humaneval_runner.py`.
- **Acceptance:** Every quantitative claim in README maps to a committed result file.

### 1.2 Make the agent-task eval (`evaluation/`) the headline story
- **Why:** `evaluation/` runs tasks through the **real `graph.invoke` production path**
  (see `evaluation/runner.py` docstring) — a stronger, more honest signal than
  HumanEval. It currently produces no summarized top-line number.
- **What:** Add an aggregate report (pass rate per category: bug_fix, refactor,
  rename_class, generate_tests, documentation, review) and surface it in the README and
  the Streamlit **Evals** tab. Commit a baseline results file.
- **Files:** `evaluation/report.py`, `evaluation/metrics.py`, `evaluation/runner.py`,
  `README.md`, `ui/app.py` (Evals tab).
- **Acceptance:** `python -m evaluation.runner --report` emits a category pass-rate
  table; README leads with that number and links the committed baseline.

### 1.3 Reconcile the two eval systems
- **Why:** `evals/` and `evaluation/` have overlapping `metrics.py`/`report.py`;
  a reviewer will ask why there are two.
- **What:** Add a short "Evaluation" section to README explaining the split
  (`evals/` = external HumanEval benchmark; `evaluation/` = internal agent-task suite on
  the production path). Extract any genuinely shared helper into `utils/` if it reduces
  duplication without forcing a rewrite. Do **not** force a merge if the domains differ.
- **Files:** `README.md`, optionally `utils/`.
- **Acceptance:** README makes the two-system split intentional and clear.

---

## Priority 2 — Make the agent loop genuinely deeper (the core gap)

> This is the "looks more capable than it is" gap: the graph is 2 nodes
> (`model → tools → model`, `agent/graph.py`) with **no internal phase hooks**, so the
> Run Manager's rich state machine (Planning/Editing/Testing/Verifying) only brackets
> the whole call instead of tracking real phases.

### 2.1 Emit phase transitions from inside the loop
- **Why:** Turn the Run Manager from a coarse wrapper into a real lifecycle tracker.
- **What:** From `agent/nodes.py`, when `ENABLE_RUN_MANAGER` is on, drive
  `RunManager.update_state(...)` at real boundaries: entering the model node →
  `Planning`/`Reviewing`; a `write_and_test` tool dispatch → `Editing` then `Testing`;
  completion → `Completed`/`Failed`. Keep it flag-gated and defensive (never crash the
  graph on a bad transition — log and continue).
- **Files:** `agent/nodes.py`, `agent/run_manager/manager.py`, `agent/graph.py`.
- **Acceptance:** With `ENABLE_RUN_MANAGER=true`, a chat turn produces a Historian
  timeline of `RunCreated → RunStateChanged(Planning) → …(Editing/Testing) → RunCompleted`
  that reflects actual tool activity, not just a start/end bracket. Flag off = unchanged.

### 2.2 Close the plan→edit→test→verify cycle
- **Why:** The Planner currently only *appends numbered steps to the prompt*
  (`agent/prompt_pipeline.py:_apply_planner_stack`); nothing verifies the plan was
  executed.
- **What:** Add a lightweight verification step: after tool rounds finish, check that
  `write_and_test` reported `rolled_back=false` (tests passed) before the run is marked
  `Completed`; otherwise mark `Verifying`→`Failed` with the failure reason. This uses the
  existing `tool_rounds`/state fields — no new engine.
- **Files:** `agent/nodes.py` (`should_continue`, `call_tools`), `agent/state.py`,
  `agent/run_manager/manager.py`.
- **Acceptance:** A task whose edit breaks tests ends in `Failed` with a captured
  reason; a passing edit ends in `Completed`. Covered by a new test.

---

## Priority 3 — Make one subsystem load-bearing by default

### 3.1 Promote Repository Intelligence (or Context Manager) to default-on
- **Why:** Six flags all default **off** reads as "built to spec, never used." One
  default-on subsystem, justified by an eval delta, is far more convincing.
- **What:** Pick the lowest-risk, highest-value flag (candidate:
  `ENABLE_REPOSITORY_INTELLIGENCE` — pure prompt enrichment, already wired through
  `assemble_agent_prompt`). Run the `evaluation/` suite (item 1.2) **flag-off vs
  flag-on**; if it helps, flip its default to `True` and record the before/after numbers
  in the README. Keep an env override to disable.
- **Files:** `config.py` (both `Settings` + dataclass fallback), `README.md`,
  `evaluation/` baseline results.
- **Acceptance:** README shows a measured pass-rate delta justifying the new default;
  base behavior documented as changed intentionally; env override still works.

---

## Priority 4 — Honest CI badge

### 4.1 Widen the mypy gate
- **Why:** `ci.yml` type-checks `agent evals github_integration retrieval review sandbox
  utils` but **excludes** `evaluation config.py main.py mcp_server.py ui`. The green
  badge overstates coverage.
- **What:** Incrementally add `evaluation`, `config.py`, `main.py` to the mypy target;
  fix or narrowly-`# type: ignore` the errors that surface (mirror the disciplined
  approach already used in `agent/nodes.py`/`graph.py`). Add remaining packages once green.
- **Files:** `.github/workflows/ci.yml`, plus targeted fixes in the newly-covered files.
- **Acceptance:** Expanded mypy target passes locally and in CI; ruff + pytest still green.

### 4.2 Fix the README badge URLs
- **Why:** Badges point at `OWNER/REPO` placeholders.
- **What:** Replace with the real GitHub slug (or remove until published).
- **Files:** `README.md`.
- **Acceptance:** Badges resolve or are absent — no dead placeholders.

---

## Sequencing & effort

| Order | Item | Effort | Risk | Payoff |
|------|------|--------|------|--------|
| 1 | 0.1–0.2 hygiene | S | low | clean review surface |
| 2 | 1.1 verify HumanEval | S | low | removes credibility risk |
| 3 | 1.2 eval headline | M | low | strongest single signal |
| 4 | 1.3 reconcile evals | S | low | pre-empts "why two?" |
| 5 | 4.2 badge URLs | S | low | polish |
| 6 | 2.1 phase transitions | M | med | core depth |
| 7 | 2.2 verify cycle | M | med | core depth |
| 8 | 3.1 default-on subsystem | M | med | "measurably better" |
| 9 | 4.1 widen mypy | M | low | honest badge |

`S` ≈ <½ day, `M` ≈ ½–1 day.

## Definition of done (whole plan)

- README's every quantitative claim is backed by a committed result file.
- The `evaluation/` suite emits a category pass-rate baseline, surfaced in README + UI.
- With `ENABLE_RUN_MANAGER=true`, the Historian timeline reflects real
  plan→edit→test→verify phases, not a start/end bracket.
- At least one V2.1 subsystem is default-on with a measured eval justification.
- CI mypy covers `evaluation`, `config.py`, `main.py`; ruff + pytest + mypy all green.
- `git status` is clean of run/artifact churn.
