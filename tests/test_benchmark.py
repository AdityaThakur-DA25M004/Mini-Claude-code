"""Tests for the benchmark framework — fully offline via a fake executor."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.historian.bus import get_event_bus, reset_event_bus
from agent.historian.events import Event, EventType
from benchmark.history import (
    HistoryStore,
    build_trends,
    check_regressions,
)
from benchmark.metrics import RunOutcome, extract_metrics
from benchmark.models import BenchmarkMetrics, BenchmarkReport, ModeRunResult
from benchmark.modes import (
    ALL_FLAGS,
    MODES,
    apply_mode,
    get_mode,
    resolve_modes,
)
from benchmark.report import to_csv, to_html, to_json, to_markdown, write_reports
from benchmark.runner import BenchmarkRunner, aggregate
from benchmark.suite import ad_hoc_suite, builtin_suites, list_suites, load_suite
from evaluation.models import EvalTask

# ── helpers ─────────────────────────────────────────────────────────────────────


def _task(**kw) -> EvalTask:
    # repository="" → description-only synthetic task (no fixture on disk); the
    # real executor is stubbed by FakeExecutor in these tests anyway.
    d = {"id": "t1", "category": "bug_fix", "description": "fix it",
         "difficulty": "easy", "repository": ""}
    return EvalTask(**{**d, **kw})


def _ev(event_type: EventType, **metadata) -> Event:
    return Event(session_id="s", tool_name="x", event_type=event_type, metadata=metadata)


def _clean_run_events() -> list[Event]:
    """A tidy successful run: read 2 files, one passing test, 3 iterations."""
    return [
        _ev(EventType.RepositoryParsed, files=10),
        _ev(EventType.FileRead, path="a.py"),
        _ev(EventType.FileRead, path="b.py"),
        _ev(EventType.FileRead, path="a.py"),  # re-read → reused evidence
        _ev(EventType.RepositorySearch, query="login"),
        _ev(EventType.RepositorySearch, query="login"),  # duplicate query
        _ev(EventType.IterationCompleted, open_tasks=3, confidence=0.4,
            evidence_collected=2, evidence_missing=2),
        _ev(EventType.IterationCompleted, open_tasks=0, confidence=0.9,
            evidence_collected=4, evidence_missing=0),
        _ev(EventType.FileWrite, path="a.py"),
        _ev(EventType.TestRun, passed=True),
    ]


class FakeExecutor:
    """Deterministic executor that emits preset events per mode."""

    def __init__(self, events_by_mode: dict[str, list[Event]] | None = None,
                 outcome: RunOutcome | None = None) -> None:
        self._events_by_mode = events_by_mode or {}
        self._outcome = outcome
        self.seen_flags: dict[str, dict[str, bool]] = {}

    def __call__(self, task, mode, run_id):
        # Record what flags were live when we ran (proves apply_mode worked).
        from config import settings
        self.seen_flags[mode.name] = {f: getattr(settings, f) for f in ALL_FLAGS}
        events = self._events_by_mode.get(mode.name, _clean_run_events())
        outcome = self._outcome or RunOutcome(
            success=True, input_tokens=100, output_tokens=50, cost=0.01, total_ms=1234.0,
            response="done",
        )
        return events, outcome


# ── modes ───────────────────────────────────────────────────────────────────────


class TestModes:
    def test_five_modes_registered(self):
        assert set(MODES) == {
            "baseline", "reasoning_loop", "repository_advisor",
            "review_agent", "full_pipeline",
        }

    def test_baseline_enables_nothing(self):
        assert MODES["baseline"].enabled_flags() == []

    def test_full_pipeline_enables_everything_meaningful(self):
        flags = set(MODES["full_pipeline"].enabled_flags())
        assert "enable_reasoning_loop" in flags
        assert "enable_review_agent" in flags
        assert "enable_verification_pipeline" in flags

    def test_resolved_flags_are_hermetic(self):
        resolved = MODES["reasoning_loop"].resolved_flags()
        assert set(resolved) == set(ALL_FLAGS)
        assert resolved["enable_reasoning_loop"] is True
        assert resolved["enable_review_agent"] is False

    def test_apply_mode_mutates_and_restores(self):
        from config import settings
        before = {f: getattr(settings, f) for f in ALL_FLAGS}
        with apply_mode(MODES["full_pipeline"]):
            assert settings.enable_reasoning_loop is True
            assert settings.enable_verification_pipeline is True
        after = {f: getattr(settings, f) for f in ALL_FLAGS}
        assert after == before

    def test_apply_mode_forces_unnamed_flags_false(self):
        from config import settings
        settings.enable_review_agent = True
        try:
            with apply_mode(MODES["reasoning_loop"]):
                assert settings.enable_review_agent is False
        finally:
            settings.enable_review_agent = False

    def test_apply_mode_restores_on_exception(self):
        from config import settings
        before = settings.enable_reasoning_loop
        with pytest.raises(ValueError):
            with apply_mode(MODES["reasoning_loop"]):
                raise ValueError("boom")
        assert settings.enable_reasoning_loop == before

    def test_resolve_modes_all(self):
        assert len(resolve_modes(None)) == 5
        assert len(resolve_modes(["all"])) == 5
        assert [m.name for m in resolve_modes(["baseline", "review_agent"])] == \
            ["baseline", "review_agent"]

    def test_get_unknown_mode_raises(self):
        with pytest.raises(KeyError):
            get_mode("nope")


# ── metric extraction ───────────────────────────────────────────────────────────


class TestMetricExtraction:
    def _metrics(self, events=None, outcome=None) -> BenchmarkMetrics:
        return extract_metrics(
            events if events is not None else _clean_run_events(),
            outcome or RunOutcome(success=True, input_tokens=100, output_tokens=50,
                                  cost=0.02, total_ms=500.0),
        )

    def test_execution_metrics(self):
        m = self._metrics()
        assert m.task_success is True
        assert m.correctness == 1.0            # a passing TestRun
        assert m.task_completion == 1.0        # open_tasks 3 -> 0
        assert m.iterations == 2

    def test_efficiency_metrics(self):
        m = self._metrics()
        assert m.latency_ms == 500.0
        assert m.total_tokens == 150
        assert m.retrieval_count == 2
        # tool activity: 3 reads + 2 searches + 1 write + 1 test = 7
        assert m.tool_calls == 7
        assert m.duplicate_tool_calls >= 2     # re-read a.py + repeat search

    def test_repository_metrics(self):
        m = self._metrics()
        assert m.explored_files == 2           # a.py, b.py distinct
        assert m.reused_evidence == 2          # a.py accessed 3× (2 reads + 1 write)
        assert m.repository_coverage == 0.2    # 2 / 10 known files
        assert 0.0 <= m.search_efficiency <= 1.0
        assert m.search_efficiency == 0.5      # 1 distinct of 2 searches

    def test_reasoning_metrics(self):
        m = self._metrics()
        assert m.final_confidence == 0.9
        # calibration = 1 - |0.9 - 1.0| = 0.9
        assert m.confidence_calibration == 0.9
        assert m.evidence_quality == 1.0       # last snapshot 4 collected / 0 missing

    def test_review_and_verification_metrics(self):
        events = _clean_run_events() + [
            _ev(EventType.VerificationPipelineCompleted,
                decision="return_to_editing",
                counts={"critical": 1, "major": 2},
                stage_statuses={"static_analysis": "failed", "test_execution": "passed"}),
        ]
        m = self._metrics(events)
        assert m.review_iterations == 1
        assert m.review_findings == 3          # 1 critical + 2 major
        assert m.verification_failures == 2    # 1 failed stage + 1 return_to_editing
        assert m.planner_revisions == 1        # return_to_editing → replan

    def test_baseline_run_degrades_gracefully(self):
        # No reasoning/review/repo events — just a bare successful run.
        m = extract_metrics([], RunOutcome(success=True, total_ms=42.0))
        assert m.task_success is True
        assert m.iterations == 0
        # Unmeasured signals are None (not a misleading 0.0/1.0): no planner
        # snapshots → task_completion/planner_quality n/a; no test → correctness
        # and calibration n/a.
        assert m.task_completion is None
        assert m.correctness is None
        assert m.confidence_calibration is None
        assert m.planner_quality is None
        assert m.search_efficiency == 1.0      # no searches

    def test_planner_quality_distinct_from_task_completion(self):
        # A replan should discount planner_quality below evidence_quality while
        # leaving task_completion (open-task ratio) untouched — proving they are
        # no longer the same number.
        events = _clean_run_events() + [
            _ev(EventType.VerificationPipelineCompleted, decision="return_to_editing",
                counts={"critical": 1}, stage_statuses={"s": "failed"}),
        ]
        m = self._metrics(events)
        assert m.task_completion == 1.0
        assert m.planner_quality is not None
        assert m.planner_quality < m.task_completion


# ── runner + aggregation ────────────────────────────────────────────────────────


class TestRunner:
    def test_run_task_across_all_modes(self):
        runner = BenchmarkRunner(executor=FakeExecutor(), publish=False)
        report = runner.run_task(_task())
        assert isinstance(report, BenchmarkReport)
        assert len(report.results) == 5        # one per mode
        assert {r.mode for r in report.results} == set(MODES)

    def test_apply_mode_flags_visible_to_executor(self):
        fake = FakeExecutor()
        BenchmarkRunner(executor=fake, publish=False).run_task(_task())
        # In full_pipeline the executor saw the flags on
        assert fake.seen_flags["full_pipeline"]["enable_verification_pipeline"] is True
        assert fake.seen_flags["baseline"]["enable_reasoning_loop"] is False

    def test_aggregates_have_deltas_vs_baseline(self):
        fast = RunOutcome(success=True, total_ms=100.0, input_tokens=10, output_tokens=5)
        slow = RunOutcome(success=True, total_ms=900.0, input_tokens=10, output_tokens=5)
        # give full_pipeline higher latency via a distinct executor per mode
        report = BenchmarkRunner(
            executor=_PerModeOutcome({"baseline": fast, "full_pipeline": slow}),
            publish=False,
        ).run_task(_task())
        base = report.aggregate_for("baseline")
        full = report.aggregate_for("full_pipeline")
        assert base.deltas_vs_baseline == {}   # baseline has no deltas
        assert full.deltas_vs_baseline["latency_ms"] == pytest.approx(800.0)

    def test_runner_publishes_historian_events(self):
        reset_event_bus()
        seen: list[Event] = []
        get_event_bus().subscribe(seen.append)
        BenchmarkRunner(executor=FakeExecutor(), publish=True).run_task(_task())
        types = {e.event_type for e in seen}
        assert EventType.BenchmarkStarted in types
        assert EventType.BenchmarkModeCompleted in types
        assert EventType.BenchmarkCompleted in types
        reset_event_bus()

    def test_failing_cell_does_not_sink_sweep(self):
        class Boom:
            def __call__(self, task, mode, run_id):
                if mode.name == "baseline":
                    raise RuntimeError("exec exploded")
                return _clean_run_events(), RunOutcome(success=True, total_ms=1.0)

        report = BenchmarkRunner(executor=Boom(), publish=False).run_task(_task())
        assert len(report.results) == 5
        baseline_res = next(r for r in report.results if r.mode == "baseline")
        assert baseline_res.success is False
        assert "exploded" in baseline_res.error

    def test_aggregate_pure_function(self):
        results = [
            ModeRunResult(task_id="t", mode="baseline", run_id="r1", success=True,
                          metrics=BenchmarkMetrics(correctness=1.0, latency_ms=100)),
            ModeRunResult(task_id="t", mode="baseline", run_id="r2", success=False,
                          metrics=BenchmarkMetrics(correctness=0.0, latency_ms=200)),
        ]
        aggs = aggregate(results, ["baseline"], "baseline")
        assert aggs[0].runs == 2
        assert aggs[0].success_rate == 0.5
        assert aggs[0].means["correctness"] == 0.5
        assert aggs[0].means["latency_ms"] == 150.0


class _PerModeOutcome:
    def __call__(self, task, mode, run_id):
        return _clean_run_events(), self.outcomes.get(
            mode.name, RunOutcome(success=True, total_ms=500.0, input_tokens=10, output_tokens=5)
        )

    def __init__(self, outcomes):
        self.outcomes = outcomes


# ── suites ──────────────────────────────────────────────────────────────────────


class TestSuites:
    def test_builtin_suites_present(self):
        names = list_suites()
        assert "smoke" in names
        assert "full" in names
        assert "bug_fix" in names

    def test_load_builtin_suite(self):
        suite = load_suite("smoke")
        assert suite.name == "smoke"
        assert suite.task_ids == ["fix_divide_zero"]

    def test_json_suite_discovered(self):
        # the committed example suite under benchmark/suites/
        assert "bug_fix_all_modes" in list_suites()
        suite = load_suite("bug_fix_all_modes")
        assert suite.categories == ["bug_fix"]

    def test_suite_resolves_tasks_by_category(self):
        suite = load_suite("bug_fix")
        tasks = suite.resolve_tasks()
        assert tasks and all(t.category == "bug_fix" for t in tasks)

    def test_suite_resolves_modes(self):
        suite = builtin_suites()["smoke"]
        assert len(suite.resolve_modes()) == 5

    def test_ad_hoc_unknown_task_raises(self):
        with pytest.raises(FileNotFoundError):
            ad_hoc_suite(["not_a_real_task"], None, None)

    def test_load_unknown_suite_raises(self):
        with pytest.raises(FileNotFoundError):
            load_suite("does_not_exist")


# ── reports ─────────────────────────────────────────────────────────────────────


def _sample_report() -> BenchmarkReport:
    return BenchmarkRunner(executor=FakeExecutor(), publish=False).run_task(_task())


class TestReports:
    def test_json_roundtrips(self):
        report = _sample_report()
        restored = BenchmarkReport(**json.loads(to_json(report)))
        assert restored.benchmark_id == report.benchmark_id
        assert len(restored.results) == 5

    def test_csv_has_header_and_rows(self):
        csv_text = to_csv(_sample_report())
        lines = [ln for ln in csv_text.splitlines() if ln.strip()]
        assert lines[0].startswith("task_id,task_category,mode")
        assert "correctness" in lines[0]
        assert len(lines) == 6                 # header + 5 mode rows

    def test_markdown_has_comparison_table(self):
        md = to_markdown(_sample_report())
        assert "# Benchmark Report" in md
        assert "Mode comparison" in md
        assert "baseline" in md
        assert "correctness" in md

    def test_html_is_selfcontained_dashboard(self):
        html = to_html(_sample_report())
        assert "<!DOCTYPE html>" in html
        assert "Benchmark Dashboard" in html
        assert "http://" not in html and "https://" not in html  # no external deps

    def test_write_reports_creates_four_files(self, tmp_path: Path):
        paths = write_reports(_sample_report(), tmp_path)
        for kind in ("json", "md", "html", "csv"):
            assert paths[kind].exists()
        assert (tmp_path / "benchmark.html").read_text().startswith("<!DOCTYPE html>")


# ── history / regression / trends ───────────────────────────────────────────────


class TestHistory:
    def test_save_load_latest(self, tmp_path: Path):
        store = HistoryStore(tmp_path)
        report = _sample_report()
        store.save(report)
        assert store.load(report.benchmark_id).benchmark_id == report.benchmark_id
        assert store.latest().benchmark_id == report.benchmark_id
        assert len(store.load_all()) == 1

    def test_promote_and_read_baseline(self, tmp_path: Path):
        store = HistoryStore(tmp_path)
        report = _sample_report()
        store.promote_baseline(report)
        assert store.baseline().benchmark_id == report.benchmark_id

    def test_regression_detects_worse_correctness(self, tmp_path: Path):
        base = _report_with(correctness=1.0)
        curr = _report_with(correctness=0.0)
        reg = check_regressions(curr, base)
        assert reg.passed is False
        assert any(f.metric == "correctness" and f.direction == "regressed"
                   for f in reg.regressed)

    def test_regression_detects_improvement(self, tmp_path: Path):
        base = _report_with(correctness=0.0)
        curr = _report_with(correctness=1.0)
        reg = check_regressions(curr, base)
        assert reg.passed is True
        assert any(f.metric == "correctness" and f.direction == "improved"
                   for f in reg.improved)

    def test_regression_passes_within_tolerance(self):
        base = _report_with(correctness=1.0)
        curr = _report_with(correctness=1.0)
        reg = check_regressions(curr, base)
        assert reg.passed is True
        assert reg.regressed == []

    def test_lower_is_better_latency_regression(self):
        base = _report_with(latency_ms=100.0)
        curr = _report_with(latency_ms=100000.0)
        # latency default tolerance is huge (env-sensitive) → not a regression
        reg = check_regressions(curr, base)
        assert reg.passed is True
        # but with a tight tolerance it should regress
        reg2 = check_regressions(curr, base, tolerances={"latency_ms": 10.0})
        assert reg2.passed is False

    def test_per_task_regression_hidden_by_mean(self):
        # Two tasks: one improves, one regresses by the same amount → mean delta
        # is ~0, so the mode-level check misses it. The per-task pass must catch
        # the regressed task.
        def _rep(v_a: float, v_b: float) -> BenchmarkReport:
            rows = [
                ModeRunResult(task_id="a", mode="baseline", run_id="ra", success=True,
                              metrics=BenchmarkMetrics(correctness=v_a)),
                ModeRunResult(task_id="b", mode="baseline", run_id="rb", success=True,
                              metrics=BenchmarkMetrics(correctness=v_b)),
            ]
            import uuid
            return BenchmarkReport(
                benchmark_id="b_" + uuid.uuid4().hex[:6], modes=["baseline"],
                task_ids=["a", "b"], results=rows,
                aggregates=aggregate(rows, ["baseline"], "baseline"),
            )

        base = _rep(1.0, 0.0)
        curr = _rep(0.0, 1.0)   # task a regressed, task b improved; mean unchanged
        reg = check_regressions(curr, base)
        assert reg.passed is False
        assert any(f.task_id == "a" and f.metric == "correctness"
                   for f in reg.regressed)

    def test_build_trends_across_runs(self):
        r1 = _report_with(correctness=0.5)
        r2 = _report_with(correctness=1.0)
        r2.created_at = r1.created_at + 10
        series = build_trends([r1, r2], modes=["baseline"], metrics=["correctness"])
        assert len(series) == 1
        assert [p.value for p in series[0].points] == [0.5, 1.0]

    def test_trends_render_in_html(self):
        r1 = _report_with(correctness=0.5)
        r2 = _report_with(correctness=1.0)
        r2.created_at = r1.created_at + 10
        trends = build_trends([r1, r2], modes=["baseline"], metrics=["correctness"])
        html = to_html(r2, trends=trends)
        assert "Historical trends" in html
        assert "<svg" in html


def _report_with(**metric_overrides) -> BenchmarkReport:
    """A minimal one-mode report whose baseline aggregate has given means."""
    metrics = BenchmarkMetrics(**metric_overrides)
    result = ModeRunResult(task_id="t", mode="baseline", run_id="r", success=True, metrics=metrics)
    aggs = aggregate([result], ["baseline"], "baseline")
    import uuid
    return BenchmarkReport(
        benchmark_id="b_" + uuid.uuid4().hex[:6],
        modes=["baseline"], task_ids=["t"], results=[result], aggregates=aggs,
    )
