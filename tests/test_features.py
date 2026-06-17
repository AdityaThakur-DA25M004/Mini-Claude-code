"""Tests for the 5 high-value features: patch, run history, eval report, PR bot, file editing."""

from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch as mock_patch

import pytest

from agent.workspace.patcher import Workspace, FileChange, PatchProposal, PatchError
from agent.workspace.test_runner import run_tests, apply_patch_and_test
from agent.run_history import RunHistory, RunRecord


# ── Feature 1: Patch workflow ─────────────────────────────────────────────────

def test_filechange_diff():
    c = FileChange(path="a.py", old_content="x = 1\n", new_content="x = 2\n")
    diff = c.diff()
    assert "-x = 1" in diff
    assert "+x = 2" in diff


def test_filechange_stat():
    c = FileChange(path="a.py", old_content="line1\nline2\n",
                   new_content="line1\nline2\nline3\n")
    added, removed = c.stat()
    assert added == 1
    assert removed == 0


def test_filechange_is_new_file():
    c = FileChange(path="new.py", old_content="", new_content="content", is_new_file=True)
    assert c.is_new_file


def test_workspace_propose_write(tmp_path):
    ws = Workspace(tmp_path)
    change = ws.propose_write("hello.py", "print('hi')\n")
    assert change.is_new_file
    assert not (tmp_path / "hello.py").exists()  # propose does not write


def test_workspace_apply_writes_file(tmp_path):
    ws = Workspace(tmp_path)
    proposal = ws.propose_patch({"hello.py": "print('hi')\n"})
    written = ws.apply(proposal)
    assert "hello.py" in written
    assert (tmp_path / "hello.py").read_text() == "print('hi')\n"


def test_workspace_rejects_path_traversal(tmp_path):
    ws = Workspace(tmp_path)
    with pytest.raises(PatchError, match="escapes workspace"):
        ws.propose_write("../../etc/passwd", "malicious")


def test_workspace_rejects_absolute_path(tmp_path):
    ws = Workspace(tmp_path)
    # On POSIX "/etc/passwd" is absolute → "Absolute" error.
    # On Windows it lacks a drive letter, so it's caught as an escape instead.
    # Either rejection is correct — both block the write.
    with pytest.raises(PatchError, match="Absolute|escapes"):
        ws._resolve("/etc/passwd")


def test_workspace_rejects_protected_name(tmp_path):
    ws = Workspace(tmp_path)
    with pytest.raises(PatchError, match="protected"):
        ws.propose_write(".env", "SECRET=1")


def test_workspace_rejects_non_editable_suffix(tmp_path):
    ws = Workspace(tmp_path)
    with pytest.raises(PatchError, match="not editable"):
        ws.propose_write("data.bin", "binary")


def test_workspace_rollback(tmp_path):
    ws = Workspace(tmp_path)
    (tmp_path / "f.py").write_text("original\n", encoding="utf-8")
    proposal = ws.propose_patch({"f.py": "modified\n"})
    ws.apply(proposal)
    assert (tmp_path / "f.py").read_text() == "modified\n"
    ws.rollback()
    assert (tmp_path / "f.py").read_text() == "original\n"


def test_workspace_rollback_removes_new_file(tmp_path):
    ws = Workspace(tmp_path)
    proposal = ws.propose_patch({"new.py": "content\n"})
    ws.apply(proposal)
    assert (tmp_path / "new.py").exists()
    ws.rollback()
    assert not (tmp_path / "new.py").exists()


def test_proposal_preview_and_total_stat(tmp_path):
    ws = Workspace(tmp_path)
    proposal = ws.propose_patch({"a.py": "x\n", "b.py": "y\n"}, summary="two files")
    preview = proposal.preview()
    assert "a.py" in preview and "b.py" in preview
    files, added, removed = proposal.total_stat()
    assert files == 2


def test_apply_patch_and_test_passes(tmp_path):
    ws = Workspace(tmp_path)
    # Write a module + a passing test
    proposal = ws.propose_patch({
        "mymod.py": "def add(a, b):\n    return a + b\n",
        "test_mymod.py": "from mymod import add\n\ndef test_add():\n    assert add(2, 2) == 4\n",
    })
    result, written, rolled_back = apply_patch_and_test(ws, proposal)
    assert result.passed
    assert not rolled_back
    assert (tmp_path / "mymod.py").exists()


def test_apply_patch_and_test_rolls_back_on_failure(tmp_path):
    ws = Workspace(tmp_path)
    proposal = ws.propose_patch({
        "mymod.py": "def add(a, b):\n    return a - b\n",  # bug
        "test_mymod.py": "from mymod import add\n\ndef test_add():\n    assert add(2, 2) == 4\n",
    })
    result, written, rolled_back = apply_patch_and_test(ws, proposal)
    assert not result.passed
    assert rolled_back
    assert not (tmp_path / "mymod.py").exists()  # rolled back


# ── Feature 2: Run history ────────────────────────────────────────────────────

def test_run_history_record_and_list(tmp_path):
    h = RunHistory(tmp_path / "runs.sqlite")
    rec = h.record(kind="chat", prompt="test prompt", model="claude-test",
                   cost_usd=0.01, latency_s=1.5, prompt_version="v1")
    assert rec.run_id
    rows = h.list_runs()
    assert len(rows) == 1
    assert rows[0].model == "claude-test"
    assert rows[0].cost_usd == 0.01


def test_run_history_stats(tmp_path):
    h = RunHistory(tmp_path / "runs.sqlite")
    for i in range(3):
        h.record(kind="eval", prompt="p", model="m", cost_usd=0.02,
                 latency_s=2.0, test_passed=(i % 2 == 0))
    stats = h.stats()
    assert stats["total_runs"] == 3
    assert stats["total_cost_usd"] == pytest.approx(0.06, abs=0.001)
    assert stats["pass_rate"] == pytest.approx(2 / 3, abs=0.01)


def test_run_history_tools_used_roundtrip(tmp_path):
    h = RunHistory(tmp_path / "runs.sqlite")
    h.record(kind="chat", prompt="p", model="m",
             tools_used=["generate_code", "read_file"])
    assert h.list_runs()[0].tools_used == ["generate_code", "read_file"]


def test_run_history_filter_by_kind(tmp_path):
    h = RunHistory(tmp_path / "runs.sqlite")
    h.record(kind="chat", prompt="a", model="m")
    h.record(kind="eval", prompt="b", model="m")
    h.record(kind="eval", prompt="c", model="m")
    assert len(h.list_runs(kind="eval")) == 2
    assert len(h.list_runs(kind="chat")) == 1


def test_run_history_ordering(tmp_path):
    h = RunHistory(tmp_path / "runs.sqlite")
    first = h.record(kind="chat", prompt="old", model="m")
    time.sleep(0.01)
    second = h.record(kind="chat", prompt="new", model="m")
    rows = h.list_runs()
    assert rows[0].run_id == second.run_id  # newest first


def test_run_history_metadata_roundtrip(tmp_path):
    h = RunHistory(tmp_path / "runs.sqlite")
    h.record(kind="eval", prompt="p", model="m",
             metadata={"task_id": "HumanEval/0", "iterations": 2})
    rec = h.list_runs()[0]
    assert rec.metadata["task_id"] == "HumanEval/0"
    assert rec.metadata["iterations"] == 2


def test_run_history_stats_by_kind(tmp_path):
    h = RunHistory(tmp_path / "runs.sqlite")
    h.record(kind="chat", prompt="a", model="m")
    h.record(kind="review", prompt="b", model="m")
    stats = h.stats()
    assert stats["by_kind"].get("chat") == 1
    assert stats["by_kind"].get("review") == 1


# ── Feature 3: Eval report ────────────────────────────────────────────────────

def _results_dict() -> dict:
    return {
        "pass_at_1": 0.6, "total": 5,
        "model": "claude-test", "prompt_version": "v1",
        "total_cost_usd": 0.05, "cost_per_problem": 0.01,
        "by_problem": [
            {"task_id": f"t/{i}", "passed": i < 3, "iterations": 1,
             "latency_s": 1.0 + i, "cost_usd": 0.01, "error": ""}
            for i in range(5)
        ],
    }


def test_compute_report_fields():
    from evals.report import compute_report
    report = compute_report(_results_dict())
    assert report.pass_at_1 == 0.6
    assert report.passed == 3
    assert report.total == 5
    assert report.avg_latency_s == pytest.approx(3.0, abs=0.1)
    assert report.model == "claude-test"


def test_compute_report_percentiles():
    from evals.report import compute_report
    report = compute_report(_results_dict())
    assert report.median_latency_s == pytest.approx(3.0, abs=0.1)
    assert report.p95_latency_s >= report.median_latency_s


def test_render_markdown():
    from evals.report import compute_report, render_markdown
    md = render_markdown(compute_report(_results_dict()))
    assert "pass@1" in md.lower() or "pass" in md.lower()
    assert "claude-test" in md


def test_generate_writes_chart_and_markdown(tmp_path, monkeypatch):
    import json
    from evals.report import generate
    # generate() writes into ./evals/results — run inside tmp_path to isolate
    monkeypatch.chdir(tmp_path)
    results = tmp_path / "latest.json"
    results.write_text(json.dumps(_results_dict()), encoding="utf-8")
    md_path, chart_path = generate(results)          # (markdown, chart) order
    assert Path(md_path).exists()
    assert Path(md_path).suffix == ".md"
    # chart is best-effort (needs matplotlib); only assert if produced
    if chart_path and Path(chart_path).exists():
        assert Path(chart_path).suffix == ".png"


# ── Feature 4: PR bot ─────────────────────────────────────────────────────────

def _mock_pr_files(n: int):
    files = []
    for i in range(n):
        f = MagicMock()
        f.filename = f"src/file_{i}.py"
        f.patch = f"@@ -1 +1 @@\n-old_{i}\n+new_{i}\n"
        files.append(f)
    return files


def test_pr_reviewer_assembles_comment(monkeypatch):
    from github_integration.pr_reviewer import PullRequestReviewer

    monkeypatch.setattr("config.settings.github_token", "ghp_test")
    mock_reviewer = MagicMock()
    mock_reviewer.review.return_value = MagicMock(summary="Looks fine", risk="low", score=8)

    with mock_patch("github.Github") as MockGithub:
        pull = MockGithub.return_value.get_repo.return_value.get_pull.return_value
        pull.get_files.return_value = _mock_pr_files(2)
        prr = PullRequestReviewer(reviewer=mock_reviewer)
        result = prr.review("owner/repo", 1)

    assert result.files_reviewed == 2
    assert "Automated review" in result.body
    assert "file_0.py" in result.body
    assert len(result.file_reviews) == 2


def test_pr_reviewer_caps_files(monkeypatch):
    from github_integration.pr_reviewer import PullRequestReviewer

    monkeypatch.setattr("config.settings.github_token", "ghp_test")
    mock_reviewer = MagicMock()
    mock_reviewer.review.return_value = MagicMock(summary="ok", risk="low", score=7)

    with mock_patch("github.Github") as MockGithub:
        pull = MockGithub.return_value.get_repo.return_value.get_pull.return_value
        pull.get_files.return_value = _mock_pr_files(30)
        prr = PullRequestReviewer(reviewer=mock_reviewer)
        result = prr.review("owner/repo", 1, max_files=10)

    assert result.files_reviewed == 10
    assert len(result.skipped) == 20
    assert "Skipped" in result.body


def test_pr_reviewer_no_token():
    from github_integration.pr_reviewer import PullRequestReviewer
    with mock_patch("config.settings.github_token", ""):
        result = PullRequestReviewer().review("owner/repo", 1)
    assert result.files_reviewed == 0


def test_pr_reviewer_avg_score(monkeypatch):
    from github_integration.pr_reviewer import FileReview, PRReview
    review = PRReview(
        files_reviewed=2, body="",
        file_reviews=[
            FileReview("a.py", "s", "low", 8),
            FileReview("b.py", "s", "high", 4),
        ],
    )
    assert review.avg_score == 6.0


# ── Feature 5: File editing (Workspace read / tree) ───────────────────────────

def test_workspace_read_existing(tmp_path):
    (tmp_path / "f.py").write_text("hello\n", encoding="utf-8")
    ws = Workspace(tmp_path)
    assert ws.read("f.py") == "hello\n"


def test_workspace_read_missing_returns_empty(tmp_path):
    ws = Workspace(tmp_path)
    assert ws.read("nope.py") == ""


def test_workspace_file_tree(tmp_path):
    (tmp_path / "a.py").write_text("x", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.py").write_text("y", encoding="utf-8")
    ws = Workspace(tmp_path)
    tree = ws.file_tree()
    # file_tree returns OS-native relative paths; normalise for assertion
    norm = {Path(t).as_posix() for t in tree}
    assert "a.py" in norm
    assert "sub/b.py" in norm


def test_workspace_tree_skips_pycache(tmp_path):
    (tmp_path / "real.py").write_text("x", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "junk.py").write_text("junk", encoding="utf-8")
    ws = Workspace(tmp_path)
    tree = ws.file_tree()
    assert any("real.py" in t for t in tree)
    assert not any("__pycache__" in t for t in tree)


def test_workspace_tree_skips_non_editable(tmp_path):
    (tmp_path / "keep.py").write_text("x", encoding="utf-8")
    (tmp_path / "skip.bin").write_text("binary", encoding="utf-8")
    ws = Workspace(tmp_path)
    tree = ws.file_tree()
    assert any("keep.py" in t for t in tree)
    assert not any("skip.bin" in t for t in tree)


def test_run_tests_passing_suite(tmp_path):
    (tmp_path / "test_ok.py").write_text(
        "def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8"
    )
    result = run_tests(tmp_path)
    assert result.passed
    assert result.exit_code == 0


def test_run_tests_failing_suite(tmp_path):
    (tmp_path / "test_bad.py").write_text(
        "def test_bad():\n    assert False\n", encoding="utf-8"
    )
    result = run_tests(tmp_path)
    assert not result.passed
    assert result.exit_code != 0
