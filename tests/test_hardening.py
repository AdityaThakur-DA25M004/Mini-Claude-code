"""Regression tests for the weakness-audit fixes."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from utils.cache import LLMCache


# ── Fix 3: cache corruption + atomicity ──────────────────────────────────────

def test_cache_corrupt_file_treated_as_miss(tmp_path):
    cache = LLMCache(cache_dir=tmp_path)
    # Simulate a partial/corrupt write from an interrupted concurrent process
    key_path = cache._path("p", "s", "m")
    key_path.write_text("{ this is not valid json", encoding="utf-8")
    assert cache.get("p", "s", "m") is None
    # Corrupt entry must be cleaned up
    assert not key_path.exists()


def test_cache_invalid_payload_treated_as_miss(tmp_path):
    cache = LLMCache(cache_dir=tmp_path)
    cache._path("p", "s", "m").write_text(json.dumps({"wrong_key": 1}), encoding="utf-8")
    assert cache.get("p", "s", "m") is None


def test_cache_empty_response_not_stored(tmp_path):
    cache = LLMCache(cache_dir=tmp_path)
    cache.set("p", "s", "m", "")
    assert not cache._path("p", "s", "m").exists()


def test_cache_atomic_write_no_tmp_leftovers(tmp_path):
    cache = LLMCache(cache_dir=tmp_path)
    cache.set("p", "s", "m", "response text")
    assert cache.get("p", "s", "m") == "response text"
    leftovers = list(tmp_path.glob("*.tmp"))
    assert leftovers == []


def test_cache_roundtrip_still_works(tmp_path):
    cache = LLMCache(cache_dir=tmp_path)
    cache.set("prompt", "system", "model", "hello world")
    assert cache.get("prompt", "system", "model") == "hello world"


# ── Fix 2: tool dispatch hardening ───────────────────────────────────────────

def test_call_tools_unknown_tool_does_not_crash(sample_state):
    from agent.nodes import call_tools

    msg = MagicMock()
    msg.tool_calls = [{"name": "hallucinated_tool", "args": {}, "id": "call_1"}]
    sample_state["messages"].append(msg)
    result = call_tools(sample_state)
    assert "messages" in result
    # The error is reported in the tool result, not raised
    last = result["messages"][-1]
    content = last.get("content") if isinstance(last, dict) else getattr(last, "content", "")
    assert "unknown tool" in str(content).lower()


def test_call_tools_failing_tool_does_not_crash(sample_state, monkeypatch):
    from agent import nodes, tools

    boom = MagicMock()
    boom.name = "boom_tool"
    boom.invoke = MagicMock(side_effect=RuntimeError("tool exploded"))
    monkeypatch.setattr(nodes, "TOOLS", [boom])

    msg = MagicMock()
    msg.tool_calls = [{"name": "boom_tool", "args": {}, "id": "call_2"}]
    sample_state["messages"].append(msg)
    result = nodes.call_tools(sample_state)
    last = result["messages"][-1]
    content = last.get("content") if isinstance(last, dict) else getattr(last, "content", "")
    assert "error executing tool" in str(content).lower()


def test_call_tools_includes_tool_call_id(sample_state, monkeypatch):
    from agent import nodes

    ok_tool = MagicMock()
    ok_tool.name = "ok_tool"
    ok_tool.invoke = MagicMock(return_value="done")
    monkeypatch.setattr(nodes, "TOOLS", [ok_tool])

    msg = MagicMock()
    msg.tool_calls = [{"name": "ok_tool", "args": {}, "id": "call_xyz"}]
    sample_state["messages"].append(msg)
    result = nodes.call_tools(sample_state)
    last = result["messages"][-1]
    call_id = (
        last.get("tool_call_id") if isinstance(last, dict)
        else getattr(last, "tool_call_id", None)
    )
    assert call_id == "call_xyz"


# ── Fix 5: repo loader symlink + size protections ────────────────────────────

def test_repo_loader_skips_symlinks(tmp_path, monkeypatch):
    from github_integration import repo_loader

    # Build a fake "cloned repo" with a symlink pointing outside
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "good.py").write_text("def ok(): pass\n", encoding="utf-8")

    secret = tmp_path / "secret.py"
    secret.write_text("PASSWORD = 'hunter2'\n", encoding="utf-8")
    try:
        (repo / "evil.py").symlink_to(secret)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not permitted on this OS (Windows without Developer Mode)")

    monkeypatch.setattr(repo_loader, "clone_repo", lambda url, path: repo)
    store = repo_loader.load_repo(
        "https://github.com/owner/repo", str(repo), str(tmp_path / "store.pkl")
    )
    indexed_files = {c.file_path for c in store.chunks}
    assert "good.py" in indexed_files
    assert "evil.py" not in indexed_files


def test_repo_loader_skips_oversized_files(tmp_path, monkeypatch):
    from github_integration import repo_loader

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "small.py").write_text("def ok(): pass\n", encoding="utf-8")
    (repo / "huge.py").write_text("x = 1\n" * 400_000, encoding="utf-8")  # > 1MB

    monkeypatch.setattr(repo_loader, "clone_repo", lambda url, path: repo)
    store = repo_loader.load_repo(
        "https://github.com/owner/repo", str(repo), str(tmp_path / "store.pkl")
    )
    indexed_files = {c.file_path for c in store.chunks}
    assert "small.py" in indexed_files
    assert "huge.py" not in indexed_files


def test_repo_loader_rejects_non_github_url():
    from github_integration.repo_loader import RepoLoadError, _validate_github_url

    with pytest.raises(RepoLoadError):
        _validate_github_url("https://evil.com/owner/repo")
    with pytest.raises(RepoLoadError):
        _validate_github_url("git@github.com:owner/repo.git")
    _validate_github_url("https://github.com/owner/repo")  # should pass


# ── Fix 6: prompt versioning wired into generate_code ────────────────────────

def test_generate_code_uses_versioned_prompt(monkeypatch):
    from agent.tools import TOOLS

    monkeypatch.setattr("config.settings.anthropic_api_key", "sk-test")
    monkeypatch.setattr("config.settings.prompt_version", "code_gen_v2")

    captured = {}

    mock_resp = MagicMock()
    mock_resp.content = [MagicMock(type="text", text="def f(): pass")]

    def fake_create(**kwargs):
        captured.update(kwargs)
        return mock_resp

    with patch("anthropic.Anthropic") as MockClient:
        MockClient.return_value.messages.create.side_effect = fake_create
        tool = next(t for t in TOOLS if getattr(t, "name", None) == "generate_code")
        tool.invoke({"task": "test task", "language": "python"})

    from prompts.loader import get_system_prompt
    assert captured.get("system") == get_system_prompt("code_gen_v2")


# ── Fix 7: PR reviewer file cap ───────────────────────────────────────────────

def test_pr_reviewer_caps_files(monkeypatch):
    from github_integration.pr_reviewer import PullRequestReviewer

    monkeypatch.setattr("config.settings.github_token", "ghp_test")

    files = []
    for i in range(30):
        f = MagicMock()
        f.filename = f"file_{i}.py"
        f.patch = f"+ line {i}"
        files.append(f)

    mock_reviewer = MagicMock()
    mock_reviewer.review.return_value = MagicMock(summary="ok", risk="low", score=7)

    with patch("github.Github") as MockGithub:
        pull = MockGithub.return_value.get_repo.return_value.get_pull.return_value
        pull.get_files.return_value = files

        prr = PullRequestReviewer(reviewer=mock_reviewer)
        result = prr.review("owner/repo", 1, max_files=10)

    assert result.files_reviewed == 10
    assert mock_reviewer.review.call_count == 10
    assert "Skipped" in result.body
    assert len(result.skipped) == 20  # files 10–29 skipped


# ── Fix 1: real async concurrency ─────────────────────────────────────────────

def test_humaneval_runner_uses_to_thread():
    """Static check: graph.invoke must run via asyncio.to_thread, not block the loop."""
    src = Path("evals/humaneval_runner.py").read_text(encoding="utf-8")
    assert "asyncio.to_thread" in src, "run_problem must offload blocking calls to threads"


# ── Fix 4: sandbox hardening flags ───────────────────────────────────────────

def test_executor_docker_has_pids_limit():
    src = Path("sandbox/executor.py").read_text(encoding="utf-8")
    assert "pids_limit" in src, "Docker run must set pids_limit (fork-bomb protection)"
    assert "no-new-privileges" in src


def test_executor_subprocess_has_rlimits():
    src = Path("sandbox/executor.py").read_text(encoding="utf-8")
    assert "RLIMIT_NPROC" in src
    assert "RLIMIT_AS" in src
