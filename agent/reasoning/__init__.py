"""Reasoning loop subsystem (Iterative Agent Loop evolution).

Deterministic, LLM-free components that make the Observe→Think→Act loop
reasoning-aware. All are pure functions over plain ``dict`` state and are gated
at the call site by ``settings.enable_reasoning_loop`` so the default graph
behavior is unchanged.

Modules:
  observation    — intelligent observation analysis (Goal 1)
  confidence     — confidence + evidence tracking (Goal 3)
  planner        — explicit task-graph planner (Goal 2)
  effectiveness  — tool usefulness tracking (Goal 4)
  stagnation     — semantic stagnation detection (Goal 5)
  evidence       — execution evidence graph (Goal 6)
  retrieval      — gap-driven retrieval hints (Goal 7)
  reflection     — reflect node + adaptive termination (Goals 8, 9)
  telemetry      — Historian integration (Goal 10)
"""

from __future__ import annotations

from agent.reasoning import (
    confidence,
    effectiveness,
    evidence,
    observation,
    planner,
    repo_advisor,
    retrieval,
    stagnation,
    telemetry,
)
from agent.reasoning.reflection import (
    reflect,
    reflect_on,
    should_stop_adaptively,
)

__all__ = [
    "observation",
    "confidence",
    "planner",
    "effectiveness",
    "stagnation",
    "evidence",
    "retrieval",
    "telemetry",
    "repo_advisor",
    "reflect",
    "reflect_on",
    "should_stop_adaptively",
]
