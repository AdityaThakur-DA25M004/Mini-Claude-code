"""Tests for EvalRunner and supporting components — no real API calls."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from evaluation.models import EvalResult, EvalTask
from evaluation.pricing import PricingCalculator
from evaluation.runner import EvalRunner, _extract_response, _extract_tokens
from evaluation.task_loader import (
    list_task_ids,
    load_all_tasks,
    load_task,
    resolve_task_repo,
)

# ── helpers ───────────────────────────────────────────────────────────────────


def _task(**overrides) -> EvalTask:
    # repository="" → description-only synthetic task; the graph is mocked in
    # these tests, so no repository fixture is needed (and declaring a missing
    # one would now raise, by design).
    defaults = {
        "id": "test_task",
        "category": "rename",
        "description": "Rename Foo to Bar in all files.",
        "difficulty": "easy",
        "repository": "",
    }
    return EvalTask(**{**defaults, **overrides})


def _pricing(tmp_path: Path, budget: float = 4.0) -> PricingCalculator:
    return PricingCalculator(
        max_budget=budget,
        stop_threshold=0.25,
        summary_path=tmp_path / "summary.json",
    )


def _runner(tmp_path: Path, budget: float = 4.0) -> EvalRunner:
    return EvalRunner(
        runs_dir=tmp_path / "runs",
        pricing=_pricing(tmp_path, budget),
    )


# ── EvalRunner.run ─────────────────────────────────────────────────────────────


class TestEvalRunner:
    def test_run_returns_eval_result(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task()
        fake_state = {"messages": [{"role": "assistant", "content": "Done."}]}
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = fake_state
            result = runner.run(task, trace=True, report=True)
        assert isinstance(result, EvalResult)
        assert result.task_id == "test_task"

    def test_run_success_when_graph_ok(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task()
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            result = runner.run(task, trace=False, report=False)
        assert result.success is True
        assert result.error == ""

    def test_run_failure_captured_in_result(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task()
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.side_effect = RuntimeError("Model exploded")
            result = runner.run(task, trace=False, report=False)
        assert result.success is False
        assert "Model exploded" in result.error

    def test_run_writes_trace_json(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task()
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            result = runner.run(task, trace=True, report=True)
        run_dir = Path(result.run_dir)
        assert (run_dir / "trace.json").exists()

    def test_run_writes_metrics_json(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task()
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            result = runner.run(task, trace=True, report=True)
        assert (Path(result.run_dir) / "metrics.json").exists()

    def test_run_writes_report_md(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task()
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            result = runner.run(task, trace=True, report=True)
        assert (Path(result.run_dir) / "report.md").exists()

    def test_run_writes_report_html(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task()
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            result = runner.run(task, trace=True, report=True)
        html_path = Path(result.run_dir) / "report.html"
        assert html_path.exists()
        content = html_path.read_text()
        assert "<!DOCTYPE html>" in content

    def test_run_writes_prompt_txt(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task(description="My prompt text")
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            result = runner.run(task, trace=True, report=True)
        content = (Path(result.run_dir) / "prompt.txt").read_text()
        assert "My prompt text" in content

    def test_summary_json_updated(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        task = _task()
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            runner.run(task, trace=True, report=True)
        summary_path = tmp_path / "runs" / "summary.json"
        assert summary_path.exists()
        data = json.loads(summary_path.read_text())
        assert data["runs"] == 1

    def test_summary_accumulates_runs(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            runner.run(_task(id="task_a"), trace=True, report=True)
            runner.run(_task(id="task_b"), trace=True, report=True)
        summary_path = tmp_path / "runs" / "summary.json"
        data = json.loads(summary_path.read_text())
        assert data["runs"] == 2

    def test_result_has_metrics(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            result = runner.run(_task(), trace=False, report=False)
        assert result.metrics is not None
        assert result.scores is not None


# ── Budget enforcement ────────────────────────────────────────────────────────


class TestBudgetEnforcement:
    def test_raises_when_budget_exhausted(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path, budget=0.0)
        with pytest.raises(RuntimeError, match="Budget exhausted"):
            runner.run(_task())

    def test_can_run_after_recording_cost(self, tmp_path: Path) -> None:
        p = _pricing(tmp_path, budget=4.0)
        p.record_run(3.90)
        assert p.can_run() is False  # 4.00 - 3.90 = 0.10 < 0.25 threshold


# ── Helper functions ──────────────────────────────────────────────────────────


class TestHelpers:
    def test_extract_response_from_dict_messages(self) -> None:
        msgs = [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "world"},
        ]
        assert _extract_response(msgs) == "world"

    def test_extract_response_empty(self) -> None:
        assert _extract_response([]) == ""

    def test_extract_tokens_zero_for_plain_dicts(self) -> None:
        msgs = [{"role": "assistant", "content": "hi"}]
        it, ot = _extract_tokens(msgs)
        assert it == 0
        assert ot == 0

    def test_extract_tokens_from_usage_metadata(self) -> None:
        class FakeAIMsg:
            # No `usage` attr so extract_usage falls through to usage_metadata branch
            usage_metadata = {"input_tokens": 100, "output_tokens": 50}

        it, ot = _extract_tokens([FakeAIMsg()])
        assert it == 100
        assert ot == 50


# ── Task loader ───────────────────────────────────────────────────────────────


class TestTaskLoader:
    def test_load_all_tasks_returns_list(self) -> None:
        tasks = load_all_tasks()
        assert isinstance(tasks, list)
        # The curated corpus is 20 tasks; real-data corpora (e.g. materialised
        # HumanEval under evaluation/tasks/humaneval) add to it, so assert the
        # floor rather than an exact count that breaks whenever data is added.
        assert len(tasks) >= 20

    def test_load_task_by_id(self) -> None:
        task = load_task("rename_auth_service")
        assert task.id == "rename_auth_service"
        assert task.category == "rename"

    def test_load_task_not_found_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            load_task("this_task_does_not_exist")

    def test_resolve_task_repo_returns_committed_fixture(self) -> None:
        # Every shipped task has a committed repository/ fixture on disk.
        repo = resolve_task_repo(load_task("fix_divide_zero"))
        assert repo is not None and repo.is_dir()
        assert (repo / "calculator.py").exists()

    def test_resolve_task_repo_none_for_description_only(self) -> None:
        assert resolve_task_repo(_task(repository="")) is None

    def test_resolve_task_repo_raises_when_declared_fixture_missing(self) -> None:
        task = _task(repository="/definitely/not/a/real/fixture/dir")
        with pytest.raises(FileNotFoundError, match="Repository fixture missing"):
            resolve_task_repo(task)

    def test_list_task_ids_covers_curated_corpus(self) -> None:
        ids = list_task_ids()
        # At least the 20 curated tasks are always present; discovery must span
        # categories (a bug_fix and a rename) and pick up added real-data tasks.
        assert len(ids) >= 20
        assert {"fix_divide_zero", "rename_auth_service"} <= set(ids)

    def test_all_tasks_have_required_fields(self) -> None:
        for task in load_all_tasks():
            assert task.id
            assert task.category
            assert task.description
            assert task.difficulty in ("easy", "medium", "hard")

    def test_task_categories_present(self) -> None:
        tasks = load_all_tasks()
        categories = {t.category for t in tasks}
        assert "rename" in categories
        assert "bug_fix" in categories
        assert "refactor" in categories
        assert "generate_tests" in categories
        assert "review" in categories
        assert "documentation" in categories

    def test_task_counts_by_category(self) -> None:
        from collections import Counter
        counts = Counter(t.category for t in load_all_tasks())
        assert counts["rename"] == 5
        assert counts["bug_fix"] == 5
        assert counts["refactor"] == 3
        assert counts["generate_tests"] == 3
        assert counts["review"] == 2
        assert counts["documentation"] == 2


# ── Report generation ─────────────────────────────────────────────────────────


class TestReportGeneration:
    def test_trace_json_structure(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": [{"role": "assistant", "content": "done"}]}
            result = runner.run(_task(description="Rename X to Y"), trace=True, report=True)
        trace = json.loads((Path(result.run_dir) / "trace.json").read_text())
        assert "run_id" in trace
        assert "task_id" in trace
        assert "metrics" in trace
        assert "scores" in trace
        assert "events" in trace
        assert "prompt" in trace
        assert "response" in trace

    def test_metrics_json_has_all_fields(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            result = runner.run(_task(), trace=True, report=True)
        m = json.loads((Path(result.run_dir) / "metrics.json").read_text())
        for field in ["total_time_ms", "prompt_tokens", "completion_tokens",
                      "estimated_cost", "success", "scores"]:
            assert field in m

    def test_summary_json_schema(self, tmp_path: Path) -> None:
        runner = _runner(tmp_path)
        with patch("agent.graph.graph") as mock_graph:
            mock_graph.invoke.return_value = {"messages": []}
            runner.run(_task(), trace=True, report=True)
        s = json.loads((tmp_path / "runs" / "summary.json").read_text())
        for field in ["runs", "successful", "failed", "success_rate",
                      "average_runtime_ms", "total_estimated_cost", "remaining_budget"]:
            assert field in s


# ── aggregate_report (pure, cross-task) ─────────────────────────────────────────


class TestAggregateReport:
    def _records(self) -> list[dict]:
        return [
            {"category": "bug_fix", "task_id": "a", "success": True, "overall_score": 8.0},
            {"category": "bug_fix", "task_id": "b", "success": False, "overall_score": 3.0},
            {"category": "refactor", "task_id": "c", "success": True, "overall_score": 9.0},
        ]

    def test_overall_and_per_category_pass_rates(self):
        from evaluation.report import aggregate_report

        agg = aggregate_report(self._records())
        assert agg["overall"]["total"] == 3
        assert agg["overall"]["passed"] == 2
        assert agg["overall"]["pass_rate"] == round(2 / 3, 4)
        assert agg["by_category"]["bug_fix"]["pass_rate"] == 0.5
        assert agg["by_category"]["refactor"]["pass_rate"] == 1.0

    def test_empty_records_do_not_crash(self):
        from evaluation.report import aggregate_report

        agg = aggregate_report([])
        assert agg["overall"]["total"] == 0
        assert agg["overall"]["pass_rate"] == 0.0

    def test_format_and_write(self, tmp_path: Path):
        from evaluation.report import format_aggregate_report, write_aggregate

        out = tmp_path / "aggregate.json"
        agg = write_aggregate(self._records(), out)
        assert out.exists()
        assert json.loads(out.read_text())["overall"]["passed"] == 2
        table = format_aggregate_report(agg)
        assert "Overall" in table
        assert "bug_fix" in table
        assert "%" in table
