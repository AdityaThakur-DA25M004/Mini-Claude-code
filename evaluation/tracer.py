"""EvalTracer: subscribes to the EventBus and captures all pipeline events.

Maps EventType values to pipeline stage names so per-stage timings can be
derived from event timestamps without modifying any production component.
"""

from __future__ import annotations

from typing import Any

from agent.historian.events import Event, EventBus, EventType

# Map event_type value → (stage_name, marker)
# marker: "start" sets stage start; "end" sets stage end; "point" sets both.
_STAGE_MAP: dict[str, tuple[str, str]] = {
    EventType.RunCreated.value:              ("run_manager",     "start"),
    EventType.RunCompleted.value:            ("run_manager",     "end"),
    EventType.RunFailed.value:               ("run_manager",     "end"),
    EventType.PlanningStarted.value:         ("planning",        "start"),
    EventType.ExecutionPlanCreated.value:    ("planning",        "end"),
    EventType.RepositoryParsed.value:        ("repository",      "point"),
    EventType.RepositoryMapped.value:        ("repository",      "end"),
    EventType.ContextBuildStarted.value:     ("context",         "start"),
    EventType.ContextBuilt.value:            ("context",         "end"),
    EventType.ToolExecutionStarted.value:    ("tool_execution",  "start"),
    EventType.ToolExecutionCompleted.value:  ("tool_execution",  "end"),
    EventType.ToolExecutionFailed.value:     ("tool_execution",  "end"),
    EventType.TestRun.value:                 ("verification",    "point"),
}

KNOWN_STAGES = ["run_manager", "planning", "repository", "context", "tool_execution"]


class EvalTracer:
    """Passive observer: subscribes to EventBus and accumulates pipeline events."""

    def __init__(self) -> None:
        self._events: list[Event] = []
        self._stage_starts: dict[str, float] = {}
        self._stage_ends: dict[str, float] = {}
        self._stage_meta: dict[str, dict[str, Any]] = {}

    # ── lifecycle ──────────────────────────────────────────────────────────────

    def subscribe(self, bus: EventBus) -> None:
        bus.subscribe(self._on_event)

    def unsubscribe(self, bus: EventBus) -> None:
        bus.unsubscribe(self._on_event)

    def reset(self) -> None:
        self._events.clear()
        self._stage_starts.clear()
        self._stage_ends.clear()
        self._stage_meta.clear()

    # ── event callback ─────────────────────────────────────────────────────────

    def _on_event(self, event: Event) -> None:
        self._events.append(event)
        mapping = _STAGE_MAP.get(event.event_type.value)
        if mapping is None:
            return
        stage, marker = mapping
        if marker == "start":
            if stage not in self._stage_starts:
                self._stage_starts[stage] = event.timestamp
        elif marker in ("end", "point"):
            self._stage_ends[stage] = event.timestamp
            if stage not in self._stage_starts:
                self._stage_starts[stage] = event.timestamp
            self._stage_meta.setdefault(stage, {}).update(event.metadata)

    # ── queries ────────────────────────────────────────────────────────────────

    @property
    def events(self) -> list[Event]:
        return list(self._events)

    def stage_duration_ms(self, stage: str) -> float:
        start = self._stage_starts.get(stage)
        end = self._stage_ends.get(stage)
        if start is None or end is None:
            return 0.0
        return max(0.0, (end - start) * 1000)

    def stage_metadata(self, stage: str) -> dict[str, Any]:
        return dict(self._stage_meta.get(stage, {}))

    def selected_tool(self) -> str:
        for event in reversed(self._events):
            if event.event_type == EventType.ToolSelected:
                return str(event.metadata.get("tool_name", ""))
        return ""

    def retrieved_files(self) -> int:
        for event in self._events:
            if event.event_type == EventType.RepositoryParsed:
                return int(event.metadata.get("files", 0))
        return 0

    def tests_passed(self) -> bool:
        """Return True if any TestRun or PatchApplied event recorded passed=True."""
        for event in self._events:
            if event.event_type in (EventType.TestRun, EventType.PatchApplied):
                if event.metadata.get("passed") is True:
                    return True
        return False

    def build_stages(self) -> list[dict[str, Any]]:
        """Return a list of stage dicts for trace.json (start/end/duration/metadata)."""
        from evaluation.models import StageTrace

        stages = []
        for stage in KNOWN_STAGES:
            start = self._stage_starts.get(stage)
            if start is None:
                continue
            end = self._stage_ends.get(stage, start)
            stages.append(
                StageTrace(
                    stage=stage,
                    start_ts=start,
                    end_ts=end,
                    duration_ms=self.stage_duration_ms(stage),
                    metadata=self.stage_metadata(stage),
                ).model_dump()
            )
        return stages

    def events_as_dicts(self) -> list[dict[str, Any]]:
        return [
            {
                "event_type": e.event_type.value,
                "timestamp": e.timestamp,
                "tool_name": e.tool_name,
                "session_id": e.session_id,
                "metadata": e.metadata,
            }
            for e in self._events
        ]
