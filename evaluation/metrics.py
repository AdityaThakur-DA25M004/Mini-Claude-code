"""Derive EvalMetrics and PipelineScores from a completed run.

MetricsCollector is stateless — it reads from the EvalTracer and raw
token/cost values supplied by the runner after graph.invoke returns.
"""

from __future__ import annotations

from typing import Any

from evaluation.models import EvalMetrics, PipelineScores
from evaluation.tracer import EvalTracer


class MetricsCollector:
    """Stateless: builds EvalMetrics and PipelineScores from a tracer snapshot."""

    def build(
        self,
        task_id: str,
        run_id: str,
        tracer: EvalTracer,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        estimated_cost: float = 0.0,
        total_time_ms: float = 0.0,
        success: bool = False,
        tests_passed: bool = False,
    ) -> EvalMetrics:
        return EvalMetrics(
            run_id=run_id,
            task_id=task_id,
            planning_time_ms=tracer.stage_duration_ms("planning"),
            repository_time_ms=tracer.stage_duration_ms("repository"),
            context_time_ms=tracer.stage_duration_ms("context"),
            tool_selection_ms=tracer.stage_duration_ms("tool_execution"),
            execution_time_ms=total_time_ms,
            verification_time_ms=tracer.stage_duration_ms("verification"),
            total_time_ms=total_time_ms,
            prompt_tokens=input_tokens,
            completion_tokens=output_tokens,
            context_tokens=input_tokens,
            estimated_cost=estimated_cost,
            selected_tool=tracer.selected_tool(),
            candidate_tools=[],
            retrieved_files=tracer.retrieved_files(),
            selected_files=tracer.retrieved_files(),
            tests_passed=tests_passed,
            warnings=[],
            success=success,
        )

    def score(self, metrics: EvalMetrics, events: list[Any]) -> PipelineScores:
        """Produce heuristic 0–10 scores for each pipeline stage.

        Scores reflect whether each stage was active and behaved well:
        - 0:   stage not active (flag off)
        - 5–7: stage active but partial data
        - 8–10: stage active and healthy
        """
        # Derive active-stage flags from emitted events (time can be 0 for fast stages)
        event_types = {e.get("event_type") if isinstance(e, dict) else getattr(e, "event_type", None) for e in events}
        # Unwrap EventType enums to their .value strings
        event_values = {getattr(v, "value", v) for v in event_types}

        planning_ran = "PlanningStarted" in event_values or "ExecutionPlanCreated" in event_values
        repository_ran = "RepositoryParsed" in event_values or "RepositoryMapped" in event_values
        context_ran = "ContextBuildStarted" in event_values or "ContextBuilt" in event_values

        # Planning
        if planning_ran or metrics.planning_time_ms > 0:
            p_score = 8.0 if metrics.planning_time_ms < 5_000 else 5.0
            p_reason = f"Planning completed in {metrics.planning_time_ms:.0f}ms"
        else:
            p_score = 0.0
            p_reason = "PlannerStack not active (ENABLE_PLANNER_STACK=false)"

        # Repository
        if repository_ran or metrics.repository_time_ms > 0 or metrics.retrieved_files > 0:
            r_score = 8.0 if metrics.retrieved_files > 0 else 4.0
            r_reason = f"Retrieved {metrics.retrieved_files} files in {metrics.repository_time_ms:.0f}ms"
        else:
            r_score = 0.0
            r_reason = "Repository Intelligence not active (ENABLE_REPOSITORY_INTELLIGENCE=false)"

        # Context
        if context_ran or metrics.context_time_ms > 0:
            c_score = 8.0 if metrics.context_tokens > 0 else 5.0
            c_reason = f"Context built: {metrics.context_tokens} tokens in {metrics.context_time_ms:.0f}ms"
        else:
            c_score = 0.0
            c_reason = "ContextManager not active (ENABLE_CONTEXT_MANAGER=false)"

        # Tool selection
        if metrics.selected_tool:
            t_score = 9.0
            t_reason = f"Tool selected: {metrics.selected_tool}"
        elif metrics.tool_selection_ms > 0:
            t_score = 7.0
            t_reason = f"Tool execution observed in {metrics.tool_selection_ms:.0f}ms"
        else:
            t_score = 0.0
            t_reason = "Tool Orchestrator not active (ENABLE_TOOL_ORCHESTRATOR=false)"

        # Verification
        if metrics.tests_passed:
            v_score = 10.0
            v_reason = "Tests passed"
        elif metrics.success:
            v_score = 6.0
            v_reason = "Execution succeeded (no test verification data)"
        else:
            v_score = 0.0
            v_reason = "Execution failed"

        # Overall: average all 5 stages so failure (V=0) always pulls the score down.
        # Floor at 5.0 on success so a passing run with disabled stages isn't penalised
        # below "acceptable" just because flags were off.
        overall = sum([p_score, r_score, c_score, t_score, v_score]) / 5
        if metrics.success and overall < 5.0:
            overall = 5.0

        return PipelineScores(
            planning_score=p_score,
            planning_reason=p_reason,
            repository_score=r_score,
            repository_reason=r_reason,
            context_score=c_score,
            context_reason=c_reason,
            tool_score=t_score,
            tool_reason=t_reason,
            verification_score=v_score,
            verification_reason=v_reason,
            overall_score=round(overall, 1),
            overall_reason=f"Average of 5 stage(s); success={metrics.success}",
        )
