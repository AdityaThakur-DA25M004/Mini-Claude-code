"""Evaluation framework domain models (Architecture V2.1 — Eval Framework)."""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, Field


class EvalTask(BaseModel):
    """A single benchmark evaluation task loaded from task.json."""

    id: str
    category: str
    description: str
    difficulty: str  # easy | medium | hard
    repository: str = "./repository"
    expected: str = "expected.json"
    tags: list[str] = Field(default_factory=list)
    schema_version: int = 1


class StageTrace(BaseModel):
    """Timing and I/O record for one pipeline stage."""

    stage: str
    start_ts: float
    end_ts: float
    duration_ms: float
    input_summary: str = ""
    output_summary: str = ""
    success: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvalMetrics(BaseModel):
    """All collected metrics for a single evaluation run."""

    run_id: str
    task_id: str
    # Stage timings
    planning_time_ms: float = 0.0
    repository_time_ms: float = 0.0
    context_time_ms: float = 0.0
    tool_selection_ms: float = 0.0
    execution_time_ms: float = 0.0
    verification_time_ms: float = 0.0
    total_time_ms: float = 0.0
    # Token counts
    prompt_tokens: int = 0
    completion_tokens: int = 0
    context_tokens: int = 0
    # Cost
    estimated_cost: float = 0.0
    # Tool
    selected_tool: str = ""
    candidate_tools: list[str] = Field(default_factory=list)
    # Repository
    retrieved_files: int = 0
    selected_files: int = 0
    # Verification
    tests_passed: bool = False
    warnings: list[str] = Field(default_factory=list)
    # Overall
    success: bool = False
    schema_version: int = 1


class PipelineScores(BaseModel):
    """Heuristic 0–10 scores for each pipeline stage."""

    planning_score: float = 0.0
    planning_reason: str = ""
    repository_score: float = 0.0
    repository_reason: str = ""
    context_score: float = 0.0
    context_reason: str = ""
    tool_score: float = 0.0
    tool_reason: str = ""
    verification_score: float = 0.0
    verification_reason: str = ""
    overall_score: float = 0.0
    overall_reason: str = ""
    schema_version: int = 1


class EvalResult(BaseModel):
    """Complete result of running one evaluation task."""

    run_id: str = Field(default_factory=lambda: "eval_" + uuid.uuid4().hex[:12])
    task_id: str
    run_dir: str = ""
    success: bool = False
    error: str = ""
    stages: list[StageTrace] = Field(default_factory=list)
    events: list[dict[str, Any]] = Field(default_factory=list)
    prompt: str = ""
    response: str = ""
    metrics: EvalMetrics | None = None
    scores: PipelineScores | None = None
    created_at: float = Field(default_factory=time.time)
    schema_version: int = 1


class EvalSummary(BaseModel):
    """Aggregate statistics written to runs/summary.json after every run."""

    runs: int = 0
    successful: int = 0
    failed: int = 0
    success_rate: float = 0.0
    average_runtime_ms: float = 0.0
    average_prompt_tokens: float = 0.0
    average_completion_tokens: float = 0.0
    total_estimated_cost: float = 0.0
    remaining_budget: float = 4.0
    # V2.1 era tracking: scores are averaged only over runs where V2.1 was active
    v21_active_since: str = ""
    v21_runs: int = 0
    planner_score: float = 0.0
    repository_score: float = 0.0
    context_score: float = 0.0
    tool_score: float = 0.0
    verification_score: float = 0.0
    schema_version: int = 1
