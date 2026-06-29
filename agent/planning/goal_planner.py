"""GoalPlanner: normalize raw user input into a structured, immutable Goal."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any, Protocol, runtime_checkable

from agent.planning.exceptions import GoalNormalizationError
from agent.planning.models import Goal


# Intent detection rules — first match wins (order matters for priority).
_INTENT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("test",     re.compile(r"\b(tests?|spec|unit[\s_-]?tests?|write[\s_-]?tests?)\b", re.I)),
    ("review",   re.compile(r"\b(review|audit|check|analyze|inspect)\b", re.I)),
    ("fix",      re.compile(r"\b(fix|bug|error|patch|correct|resolve|debug)\b", re.I)),
    ("rename",   re.compile(r"\b(rename|move)\b", re.I)),
    ("refactor", re.compile(r"\b(refactor|improve|clean[\s_-]?up|simplify|restructure)\b", re.I)),
    ("generate", re.compile(r"\b(generate|create|write|add|implement|build|scaffold)\b", re.I)),
]

# Maps intent to ContextPurpose value string (no agent.context import).
_INTENT_TO_PURPOSE: dict[str, str] = {
    "rename":   "Editing",
    "fix":      "Editing",
    "generate": "Planning",
    "test":     "Testing",
    "review":   "Review",
    "refactor": "Editing",
    "chat":     "Chat",
}


@runtime_checkable
class PlannerProvider(Protocol):
    """Injectable goal-normalization strategy for PlannerStack."""

    def plan(
        self,
        raw_input: str,
        *,
        correlation_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> Goal: ...


class GoalPlanner:
    """Converts raw user input into a structured, frozen Goal.

    Intent detection uses ordered regex rules; unmatched input falls back to
    ``"chat"``. Normalization lower-cases and collapses whitespace.
    """

    def plan(
        self,
        raw_input: str,
        *,
        correlation_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> Goal:
        raw = raw_input.strip()
        if not raw:
            raise GoalNormalizationError("raw_input must not be empty")
        intent = self._detect_intent(raw)
        return Goal(
            correlation_id=correlation_id or "corr_" + uuid.uuid4().hex,
            raw_input=raw,
            normalized=self._normalize(raw),
            intent=intent,
            context_purpose=_INTENT_TO_PURPOSE.get(intent, "Chat"),
            created_at=time.time(),
            metadata=metadata or {},
        )

    def _detect_intent(self, text: str) -> str:
        for intent, pattern in _INTENT_RULES:
            if pattern.search(text):
                return intent
        return "chat"

    def _normalize(self, text: str) -> str:
        """Lower-case, collapse whitespace, strip trailing punctuation."""
        return re.sub(r"\s+", " ", text.lower().strip()).rstrip(".")
