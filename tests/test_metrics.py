"""Tests for MetricsCollector and PipelineScores — no API calls."""

from __future__ import annotations

import pytest

from evaluation.metrics import MetricsCollector
from evaluation.models import EvalMetrics, PipelineScores
from evaluation.tracer import EvalTracer


def _collector() -> MetricsCollector:
    return MetricsCollector()


def _tracer() -> EvalTracer:
    return EvalTracer()


# ── MetricsCollector.build ────────────────────────────────────────────────────


class TestBuild:
    def test_returns_eval_metrics(self) -> None:
        m = _collector().build("t1", "r1", _tracer())
        assert isinstance(m, EvalMetrics)

    def test_task_and_run_id_set(self) -> None:
        m = _collector().build("my_task", "run_42", _tracer())
        assert m.task_id == "my_task"
        assert m.run_id == "run_42"

    def test_token_counts_passed_through(self) -> None:
        m = _collector().build("t", "r", _tracer(), input_tokens=200, output_tokens=80)
        assert m.prompt_tokens == 200
        assert m.completion_tokens == 80
        assert m.context_tokens == 200  # context_tokens mirrors input_tokens

    def test_cost_passed_through(self) -> None:
        m = _collector().build("t", "r", _tracer(), estimated_cost=0.0012)
        assert m.estimated_cost == pytest.approx(0.0012)

    def test_total_time_set(self) -> None:
        m = _collector().build("t", "r", _tracer(), total_time_ms=1234.5)
        assert m.total_time_ms == pytest.approx(1234.5)
        assert m.execution_time_ms == pytest.approx(1234.5)

    def test_success_flag(self) -> None:
        m_ok = _collector().build("t", "r", _tracer(), success=True)
        m_fail = _collector().build("t", "r", _tracer(), success=False)
        assert m_ok.success is True
        assert m_fail.success is False

    def test_tests_passed_flag(self) -> None:
        m = _collector().build("t", "r", _tracer(), tests_passed=True)
        assert m.tests_passed is True

    def test_default_zeros(self) -> None:
        m = _collector().build("t", "r", _tracer())
        assert m.planning_time_ms == 0.0
        assert m.repository_time_ms == 0.0
        assert m.context_time_ms == 0.0
        assert m.tool_selection_ms == 0.0
        assert m.prompt_tokens == 0
        assert m.completion_tokens == 0
        assert m.estimated_cost == 0.0
        assert m.selected_tool == ""
        assert m.retrieved_files == 0

    def test_tracer_stage_timings_reflected(self) -> None:
        import time

        from agent.historian.bus import EventBus
        from agent.historian.events import Event, EventType

        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        t0 = time.time()
        bus.publish(Event(session_id="s", tool_name="t", event_type=EventType.PlanningStarted, timestamp=t0))
        bus.publish(Event(session_id="s", tool_name="t", event_type=EventType.ExecutionPlanCreated, timestamp=t0 + 0.3))
        tracer.unsubscribe(bus)

        m = _collector().build("t", "r", tracer)
        assert m.planning_time_ms == pytest.approx(300.0, abs=2.0)

    def test_tracer_selected_tool_reflected(self) -> None:
        from agent.historian.bus import EventBus
        from agent.historian.events import Event, EventType

        bus = EventBus()
        tracer = EvalTracer()
        tracer.subscribe(bus)
        bus.publish(Event(session_id="s", tool_name="t", event_type=EventType.ToolSelected, metadata={"tool_name": "run_tests"}))
        tracer.unsubscribe(bus)

        m = _collector().build("t", "r", tracer)
        assert m.selected_tool == "run_tests"


# ── MetricsCollector.score ────────────────────────────────────────────────────


class TestScore:
    def test_returns_pipeline_scores(self) -> None:
        m = _collector().build("t", "r", _tracer())
        s = _collector().score(m, [])
        assert isinstance(s, PipelineScores)

    def test_all_scores_present(self) -> None:
        m = _collector().build("t", "r", _tracer())
        s = _collector().score(m, [])
        for field in ["planning_score", "repository_score", "context_score", "tool_score",
                      "verification_score", "overall_score"]:
            assert hasattr(s, field)

    def test_flags_off_all_zeros(self) -> None:
        m = _collector().build("t", "r", _tracer(), success=False)
        s = _collector().score(m, [])
        assert s.planning_score == 0.0
        assert s.repository_score == 0.0
        assert s.context_score == 0.0
        assert s.tool_score == 0.0
        assert s.verification_score == 0.0
        assert s.overall_score == 0.0

    def test_success_floor_at_five(self) -> None:
        m = _collector().build("t", "r", _tracer(), success=True)
        s = _collector().score(m, [])
        assert s.overall_score >= 5.0

    def test_tests_passed_verification_ten(self) -> None:
        m = _collector().build("t", "r", _tracer(), success=True, tests_passed=True)
        s = _collector().score(m, [])
        assert s.verification_score == 10.0

    def test_selected_tool_tool_score_nine(self) -> None:
        m = EvalMetrics(run_id="r", task_id="t", selected_tool="read_file", success=True)
        s = _collector().score(m, [])
        assert s.tool_score == 9.0

    def test_planning_active_score_nonzero(self) -> None:
        m = EvalMetrics(run_id="r", task_id="t", planning_time_ms=500.0, success=True)
        s = _collector().score(m, [])
        assert s.planning_score > 0.0

    def test_repository_active_with_files(self) -> None:
        m = EvalMetrics(run_id="r", task_id="t", retrieved_files=10, success=True)
        s = _collector().score(m, [])
        assert s.repository_score > 0.0

    def test_score_reasons_not_empty(self) -> None:
        m = _collector().build("t", "r", _tracer(), success=True)
        s = _collector().score(m, [])
        assert s.overall_reason != ""
        assert s.verification_reason != ""

    def test_overall_capped_at_ten(self) -> None:
        m = EvalMetrics(
            run_id="r", task_id="t",
            planning_time_ms=100.0,
            retrieved_files=5,
            context_time_ms=50.0,
            selected_tool="read_file",
            tests_passed=True,
            success=True,
        )
        s = _collector().score(m, [])
        assert s.overall_score <= 10.0


# ── Pricing ───────────────────────────────────────────────────────────────────


class TestPricing:
    def test_estimate_cost_positive(self) -> None:
        from evaluation.pricing import PricingCalculator
        calc = PricingCalculator()
        cost = calc.estimate_cost(1000, 500)
        assert cost >= 0.0

    def test_remaining_budget_starts_full(self, tmp_path) -> None:
        from evaluation.pricing import PricingCalculator
        calc = PricingCalculator(max_budget=4.0, summary_path=tmp_path / "s.json")
        assert calc.remaining_budget() == pytest.approx(4.0)

    def test_record_run_reduces_budget(self, tmp_path) -> None:
        from evaluation.pricing import PricingCalculator
        calc = PricingCalculator(max_budget=4.0, summary_path=tmp_path / "s.json")
        calc.record_run(0.50)
        assert calc.remaining_budget() == pytest.approx(3.50)

    def test_can_run_true_when_budget_ok(self, tmp_path) -> None:
        from evaluation.pricing import PricingCalculator
        calc = PricingCalculator(max_budget=4.0, stop_threshold=0.25, summary_path=tmp_path / "s.json")
        assert calc.can_run() is True

    def test_can_run_false_when_exhausted(self, tmp_path) -> None:
        from evaluation.pricing import PricingCalculator
        calc = PricingCalculator(max_budget=0.10, stop_threshold=0.25, summary_path=tmp_path / "s.json")
        assert calc.can_run() is False
