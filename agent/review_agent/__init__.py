"""Review Agent — deterministic-first evaluation of generated edits.

Evaluates the edits a turn produced *before completion*: correctness,
architectural consistency, regression risk, missing edge cases/tests, duplicated
or unnecessary logic, style, and maintainability, plus completion verification
(task done, planned tasks done, edit scope, impacted tests, confidence justified).

It is not a planner: it emits structured findings (severity/confidence/explanation/
affected files/suggested fix) and a decision the loop consumes. Deterministic and
offline by default; the LLM is only consulted when deterministic analysis cannot
decide and ``enable_review_agent_llm`` is set. Gated by ``enable_review_agent``.
"""

from __future__ import annotations

from agent.review_agent.agent import ReviewAgent
from agent.review_agent.graph_node import review_node, review_router
from agent.review_agent.models import (
    EditRecord,
    Finding,
    ReviewDecision,
    ReviewReport,
    Severity,
)

__all__ = [
    "ReviewAgent",
    "review_node",
    "review_router",
    "Severity",
    "ReviewDecision",
    "Finding",
    "EditRecord",
    "ReviewReport",
]
