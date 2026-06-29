"""Historian service — the event subscriber that records coding activity.

The Historian is a passive observer. It:
  - subscribes to the EventBus
  - records every event it receives
  - never calls any tool
  - never infers or fabricates reasons for changes

Per docs/historian.md, if a tool did not explicitly pass a ``reason`` in
the event metadata, the Historian records no reason — it does not guess.
"""

from __future__ import annotations

import time
from typing import Any, Protocol

from agent.historian.events import Event, EventType


class HistorianStorage(Protocol):
    """Abstract storage backend for the Historian.

    Keeps SQLite (Phase 4) out of this module. Any object satisfying this
    protocol can serve as the backend.
    """

    def store_event(self, event: Event) -> None: ...

    def get_events(
        self,
        session_id: str | None = None,
        event_type: str | None = None,
        tool_name: str | None = None,
        limit: int = 100,
    ) -> list[Event]: ...

    def store_summary(
        self, session_id: str, content: str, created_at: float, event_count: int
    ) -> None: ...

    def get_summaries(
        self, session_id: str | None = None, limit: int = 10
    ) -> list[dict[str, Any]]: ...


class InMemoryStorage:
    """Minimal in-memory storage for testing and early development."""

    def __init__(self) -> None:
        self._events: list[Event] = []
        self._summaries: list[dict[str, Any]] = []

    def store_event(self, event: Event) -> None:
        self._events.append(event)

    def get_events(
        self,
        session_id: str | None = None,
        event_type: str | None = None,
        tool_name: str | None = None,
        limit: int = 100,
    ) -> list[Event]:
        results = self._events
        if session_id is not None:
            results = [e for e in results if e.session_id == session_id]
        if event_type is not None:
            results = [e for e in results if e.event_type.value == event_type]
        if tool_name is not None:
            results = [e for e in results if e.tool_name == tool_name]
        return results[-limit:]

    def store_summary(
        self, session_id: str, content: str, created_at: float, event_count: int
    ) -> None:
        self._summaries.append({
            "session_id": session_id,
            "created_at": created_at,
            "content": content,
            "event_count": event_count,
        })

    def get_summaries(
        self, session_id: str | None = None, limit: int = 10
    ) -> list[dict[str, Any]]:
        results = self._summaries
        if session_id is not None:
            results = [s for s in results if s["session_id"] == session_id]
        return results[-limit:]


class Historian:
    """Facts-only observer of coding activity.

    Call ``subscribe(bus)`` to wire it up. From that point every event
    published on the bus is recorded in the storage backend.
    """

    def __init__(
        self,
        storage: HistorianStorage | None = None,
        summary_interval: int = 10,
    ) -> None:
        self._storage: HistorianStorage = storage or InMemoryStorage()
        self._event_count: int = 0
        self._summary_interval = summary_interval
        self._events_since_summary: int = 0

    @property
    def event_count(self) -> int:
        return self._event_count

    def on_event(self, event: Event) -> None:
        """EventBus callback — store the event as-is, no inference."""
        self._storage.store_event(event)
        self._event_count += 1
        self._events_since_summary += 1
        if self._events_since_summary >= self._summary_interval:
            self._generate_summary(event.session_id)
            self._events_since_summary = 0

    def subscribe(self, bus: "EventBus") -> None:
        """Register with an EventBus to start recording."""
        from agent.historian.events import EventBus
        bus.subscribe(self.on_event)

    def get_events(
        self,
        session_id: str | None = None,
        event_type: str | None = None,
        tool_name: str | None = None,
        limit: int = 100,
    ) -> list[Event]:
        """Retrieve recorded events, optionally filtered."""
        return self._storage.get_events(
            session_id=session_id,
            event_type=event_type,
            tool_name=tool_name,
            limit=limit,
        )

    def why_changed(self, file_path: str, session_id: str | None = None) -> str:
        """Answer 'Why was <file> modified?' from recorded metadata only.

        Returns the reason if one was explicitly provided in the event
        metadata. Never infers or fabricates a reason.
        """
        events = self._storage.get_events(session_id=session_id)
        reasons: list[str] = []
        for event in events:
            meta = event.metadata
            file_field = meta.get("file") or meta.get("path") or ""
            if file_path in file_field or file_field in file_path:
                reason = meta.get("reason")
                if reason:
                    reasons.append(reason)
        if not reasons:
            return f"No reason was recorded for changes to '{file_path}'."
        return "; ".join(reasons)

    def timeline(
        self, session_id: str | None = None, limit: int = 50
    ) -> list[dict[str, object]]:
        """Build a timeline of recorded events."""
        events = self._storage.get_events(session_id=session_id, limit=limit)
        return [
            {
                "timestamp": e.timestamp,
                "event_type": e.event_type.value,
                "tool_name": e.tool_name,
                "metadata": e.metadata,
            }
            for e in events
        ]

    # ── Incremental summaries (Phase 5) ──────────────────────────────────────

    def _generate_summary(self, session_id: str) -> str:
        """Build a facts-only summary from recent events. No LLM inference."""
        events = self._storage.get_events(session_id=session_id, limit=200)
        if not events:
            return ""

        modified_files: set[str] = set()
        test_runs: list[dict[str, Any]] = []
        failed_tests: int = 0
        searches: int = 0
        reviews: int = 0
        errors: list[str] = []

        for e in events:
            if e.event_type in (EventType.FileWrite, EventType.PatchApplied):
                f = e.metadata.get("file") or e.metadata.get("path") or ""
                if f:
                    modified_files.add(f)
            elif e.event_type == EventType.TestRun:
                passed = e.metadata.get("passed")
                test_runs.append({"passed": passed})
                if passed is False:
                    failed_tests += 1
            elif e.event_type == EventType.RepositorySearch:
                searches += 1
            elif e.event_type == EventType.ReviewRun:
                reviews += 1
            elif e.event_type == EventType.Error:
                err = e.metadata.get("error", "unknown error")
                errors.append(err)

        lines = [f"Summary ({len(events)} events, session {session_id})"]
        if modified_files:
            lines.append(f"Modified files: {', '.join(sorted(modified_files))}")
        if test_runs:
            passed_count = sum(1 for t in test_runs if t["passed"])
            lines.append(
                f"Test runs: {len(test_runs)} total, {passed_count} passed, "
                f"{failed_tests} failed"
            )
        if searches:
            lines.append(f"Repository searches: {searches}")
        if reviews:
            lines.append(f"Code reviews: {reviews}")
        if errors:
            lines.append(f"Errors: {len(errors)}")

        content = "\n".join(lines)
        self._storage.store_summary(
            session_id=session_id,
            content=content,
            created_at=time.time(),
            event_count=len(events),
        )
        return content

    def get_summary(self, session_id: str | None = None) -> str:
        """Return the most recent summary, or generate one on demand."""
        summaries = self._storage.get_summaries(session_id=session_id, limit=1)
        if summaries:
            return summaries[0]["content"]
        if session_id:
            return self._generate_summary(session_id) or "No events recorded."
        return "No summary available."

    def resume(self, session_id: str) -> dict[str, Any]:
        """Return a resume packet for continuing work (per docs/historian.md)."""
        events = self._storage.get_events(session_id=session_id, limit=200)

        modified_files: set[str] = set()
        open_issues: list[str] = []
        recent_timeline = self.timeline(session_id=session_id, limit=10)

        for e in events:
            if e.event_type in (EventType.FileWrite, EventType.PatchApplied):
                f = e.metadata.get("file") or e.metadata.get("path") or ""
                if f:
                    modified_files.add(f)
            if e.event_type == EventType.TestRun and e.metadata.get("passed") is False:
                open_issues.append(
                    f"Failed test run at {e.timestamp}"
                )
            if e.event_type == EventType.Error:
                open_issues.append(
                    e.metadata.get("error", "unknown error")
                )

        summary = self.get_summary(session_id=session_id)

        return {
            "session_id": session_id,
            "summary": summary,
            "modified_files": sorted(modified_files),
            "open_issues": open_issues,
            "recent_timeline": recent_timeline,
            "total_events": len(events),
        }

    def feature_progress(self, session_id: str) -> dict[str, Any]:
        """Return progress metrics for the current session."""
        events = self._storage.get_events(session_id=session_id, limit=500)

        files_modified: set[str] = set()
        tests_passed = 0
        tests_failed = 0
        total_searches = 0
        total_reviews = 0
        total_errors = 0

        for e in events:
            if e.event_type in (EventType.FileWrite, EventType.PatchApplied):
                f = e.metadata.get("file") or e.metadata.get("path") or ""
                if f:
                    files_modified.add(f)
            elif e.event_type == EventType.TestRun:
                if e.metadata.get("passed"):
                    tests_passed += 1
                else:
                    tests_failed += 1
            elif e.event_type == EventType.RepositorySearch:
                total_searches += 1
            elif e.event_type == EventType.ReviewRun:
                total_reviews += 1
            elif e.event_type == EventType.Error:
                total_errors += 1

        return {
            "session_id": session_id,
            "total_events": len(events),
            "files_modified": sorted(files_modified),
            "tests_passed": tests_passed,
            "tests_failed": tests_failed,
            "searches": total_searches,
            "reviews": total_reviews,
            "errors": total_errors,
        }
