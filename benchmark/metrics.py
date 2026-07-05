"""Derive :class:`BenchmarkMetrics` from Historian telemetry.

The extractor is a pure function of the events a run emitted on the global
``EventBus`` plus a small :class:`RunOutcome` carrying the values the bus does
not (wall-clock latency, token usage, cost, final response). It reuses the exact
events every subsystem already publishes — nothing new is instrumented:

* file / search / test activity   → ``FileRead``/``FileWrite``/``RepositorySearch``/``TestRun``/``PatchApplied``
* reasoning loop                  → ``IterationCompleted`` (confidence, evidence, plan)
* review & verification           → ``ReviewAgentCompleted`` / ``VerificationPipelineCompleted``
* repository intelligence         → ``RepositoryParsed`` / ``SymbolIndexed``

Metrics whose signal a mode never emits degrade to ``0`` rather than raising, so
the same schema describes baseline and full-pipeline runs alike. Several
repository/reasoning metrics are documented *proxies* (e.g. re-reads stand in for
reused evidence) — see ``docs/benchmark.md``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agent.historian.events import Event, EventType
from benchmark.models import BenchmarkMetrics

# Events that represent a distinct tool action for tool-call accounting.
_TOOL_ACTIVITY = {
    EventType.RepositorySearch, EventType.FileRead, EventType.FileWrite,
    EventType.PatchApplied, EventType.TestRun, EventType.ReviewRun,
}
_ORCHESTRATED = {EventType.ToolExecutionCompleted, EventType.ToolExecutionFailed}
_FILE_EVENTS = {EventType.FileRead, EventType.FileWrite, EventType.PatchApplied}
_FILE_KEYS = ("path", "file", "file_path", "filename")
# Review/verification decisions that map to a replan.
_REPLAN_DECISIONS = {"return_to_editing", "iterate"}


@dataclass
class RunOutcome:
    """The non-telemetry facts about a run (supplied by the executor)."""

    success: bool = False
    error: str = ""
    response: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    total_ms: float = 0.0
    final_state: dict[str, Any] = field(default_factory=dict)


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _file_of(event: Event) -> str:
    for key in _FILE_KEYS:
        val = event.metadata.get(key)
        if val:
            return str(val)
    return ""


def extract_metrics(events: list[Event], outcome: RunOutcome) -> BenchmarkMetrics:
    """Compute the full metric set from *events* and *outcome*."""
    by_type: dict[EventType, list[Event]] = {}
    for e in events:
        by_type.setdefault(e.event_type, []).append(e)

    def of(t: EventType) -> list[Event]:
        return by_type.get(t, [])

    iters = of(EventType.IterationCompleted)
    reviews = of(EventType.ReviewAgentCompleted)
    verifs = of(EventType.VerificationPipelineCompleted)
    review_events = [*reviews, *verifs]

    # ── Execution ────────────────────────────────────────────────────────────
    correctness = _correctness(events)
    task_success = bool(outcome.success)
    task_completion = _task_completion(iters, task_success)
    planner_revisions = sum(
        1 for e in review_events
        if str(e.metadata.get("decision", "")) in _REPLAN_DECISIONS
    ) + len(of(EventType.RecoveryPlanCreated))

    # ── Efficiency ───────────────────────────────────────────────────────────
    tool_calls, dup_calls = _tool_calls(events, by_type)
    retrieval = len(of(EventType.RepositorySearch))
    prompt_toks = int(outcome.input_tokens)
    completion_toks = int(outcome.output_tokens)

    # ── Repository ───────────────────────────────────────────────────────────
    read_files = [_file_of(e) for e in events if e.event_type in _FILE_EVENTS]
    read_files = [f for f in read_files if f]
    distinct_files = set(read_files)
    explored_files = len(distinct_files)
    reused_evidence = max(0, len(read_files) - explored_files)
    explored_symbols = len(of(EventType.SymbolIndexed)) or _last_meta_int(
        iters, "evidence_collected"
    )
    search_efficiency = _search_efficiency(of(EventType.RepositorySearch))
    coverage = _repository_coverage(events, of(EventType.RepositoryParsed), explored_files)

    # ── Reasoning ────────────────────────────────────────────────────────────
    final_conf = _last_meta_float(iters, "confidence")
    calibration = (1.0 - abs(final_conf - correctness)) if iters else 0.0
    evidence_quality = _evidence_quality(iters)
    review_findings = sum(_count_findings(e) for e in review_events)
    verification_failures = _verification_failures(verifs, review_events)

    return BenchmarkMetrics(
        task_success=task_success,
        task_completion=round(task_completion, 4),
        correctness=round(correctness, 4),
        iterations=len(iters),
        planner_revisions=planner_revisions,
        review_iterations=len(review_events),
        latency_ms=round(float(outcome.total_ms), 3),
        prompt_tokens=prompt_toks,
        completion_tokens=completion_toks,
        total_tokens=prompt_toks + completion_toks,
        estimated_cost=round(float(outcome.cost), 6),
        tool_calls=tool_calls,
        duplicate_tool_calls=dup_calls,
        retrieval_count=retrieval,
        repository_coverage=round(coverage, 4),
        final_confidence=round(final_conf, 4),
        confidence_calibration=round(_clamp(calibration), 4),
        evidence_quality=round(evidence_quality, 4),
        planner_quality=round(task_completion, 4),
        review_findings=review_findings,
        verification_failures=verification_failures,
        explored_files=explored_files,
        explored_symbols=explored_symbols,
        reused_evidence=reused_evidence,
        search_efficiency=round(search_efficiency, 4),
    )


# ── helpers ─────────────────────────────────────────────────────────────────────


def _correctness(events: list[Event]) -> float:
    """1.0 if any test/patch event reported passing; else 0.0.

    When no test signal exists at all the metric stays 0.0 (documented): a run
    with no verification produces no correctness evidence.
    """
    saw_test = False
    passed = False
    for e in events:
        if e.event_type in (EventType.TestRun, EventType.PatchApplied):
            saw_test = True
            if e.metadata.get("passed") is True:
                passed = True
    return 1.0 if (saw_test and passed) else 0.0


def _task_completion(iters: list[Event], success: bool) -> float:
    """Fraction of planned tasks resolved, from the reasoning snapshots.

    Uses the first snapshot's open-task count as the denominator and the last
    snapshot's as the remainder. Falls back to the binary success signal when the
    reasoning loop is off (no snapshots).
    """
    if not iters:
        return 1.0 if success else 0.0
    initial = _meta_int(iters[0], "open_tasks")
    final = _meta_int(iters[-1], "open_tasks")
    if initial <= 0:
        return 1.0 if final == 0 else 0.0
    return _clamp((initial - final) / initial)


def _tool_calls(
    events: list[Event], by_type: dict[EventType, list[Event]]
) -> tuple[int, int]:
    """(#tool calls, #duplicate calls).

    Prefer orchestrated tool events when present; otherwise count raw tool
    activity. Duplicates are repeat signatures (type + tool + target) beyond the
    first occurrence.
    """
    orchestrated = by_type.get(EventType.ToolExecutionCompleted, []) + by_type.get(
        EventType.ToolExecutionFailed, []
    )
    activity = [e for e in events if e.event_type in _TOOL_ACTIVITY]
    counted = orchestrated if orchestrated else activity

    seen: dict[tuple[str, str, str], int] = {}
    duplicates = 0
    for e in counted:
        target = _file_of(e) or str(e.metadata.get("query", "")) or str(
            e.metadata.get("tool_name", "")
        )
        sig = (e.event_type.value, e.tool_name, target)
        seen[sig] = seen.get(sig, 0) + 1
        if seen[sig] > 1:
            duplicates += 1
    return len(counted), duplicates


def _search_efficiency(searches: list[Event]) -> float:
    """Distinct queries / total queries. 1.0 when there are no searches."""
    if not searches:
        return 1.0
    distinct = {str(e.metadata.get("query", "")) for e in searches}
    return len(distinct) / len(searches)


def _repository_coverage(
    events: list[Event], parsed: list[Event], explored_files: int
) -> float:
    """explored files / known files (from a RepositoryParsed 'files' count)."""
    total = 0
    for e in parsed:
        total = max(total, _meta_int(e, "files"))
    if total <= 0:
        return 0.0
    return _clamp(explored_files / total)


def _evidence_quality(iters: list[Event]) -> float:
    if not iters:
        return 0.0
    last = iters[-1]
    collected = _meta_int(last, "evidence_collected")
    missing = _meta_int(last, "evidence_missing")
    denom = collected + missing
    return (collected / denom) if denom else 0.0


def _count_findings(event: Event) -> int:
    counts = event.metadata.get("counts")
    if isinstance(counts, dict):
        return sum(int(v) for v in counts.values() if isinstance(v, int | float))
    return 0


def _verification_failures(verifs: list[Event], review_events: list[Event]) -> int:
    """Failed verification stages plus return-to-editing decisions."""
    failed_stages = 0
    for e in verifs:
        statuses = e.metadata.get("stage_statuses")
        if isinstance(statuses, dict):
            failed_stages += sum(1 for v in statuses.values() if v == "failed")
    returns = sum(
        1 for e in review_events
        if str(e.metadata.get("decision", "")) == "return_to_editing"
    )
    return failed_stages + returns


def _meta_int(event: Event, key: str) -> int:
    try:
        return int(event.metadata.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0


def _meta_float(event: Event, key: str) -> float:
    try:
        return float(event.metadata.get(key, 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _last_meta_int(events: list[Event], key: str) -> int:
    return _meta_int(events[-1], key) if events else 0


def _last_meta_float(events: list[Event], key: str) -> float:
    return _meta_float(events[-1], key) if events else 0.0
