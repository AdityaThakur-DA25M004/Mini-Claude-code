"""Tests for the new additions: llm_client, telemetry, metrics, reviewer, compare."""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from review.metrics import CodeMetrics, FunctionComplexity, analyse
from review.reviewer import Issue, ReviewResult, Reviewer
from utils.cost import estimate_cost
from utils.telemetry import span


# ── review/metrics.py ─────────────────────────────────────────────────────────

SIMPLE_CODE = "def add(a: int, b: int) -> int:\n    return a + b\n"
COMPLEX_CODE = "\n".join([
    "def tangled(x):",
    "    if x > 0:",
    "        for i in range(x):",
    "            if i % 2 == 0:",
    "                if i > 5:",
    "                    while i > 0:",
    "                        i -= 1",
    "    elif x < 0:",
    "        try:",
    "            return abs(x)",
    "        except Exception:",
    "            pass",
    "    return x",
])


def test_analyse_returns_code_metrics():
    result = analyse(SIMPLE_CODE)
    assert isinstance(result, CodeMetrics)
    assert result.loc >= 1
    assert result.sloc >= 1


def test_analyse_complexity_positive():
    result = analyse(SIMPLE_CODE)
    assert result.avg_complexity >= 1.0
    assert result.max_complexity >= 1


def test_analyse_complex_code_higher_than_simple():
    simple = analyse(SIMPLE_CODE)
    complex_ = analyse(COMPLEX_CODE)
    assert complex_.max_complexity >= simple.max_complexity


def test_analyse_maintainability_in_range():
    result = analyse(SIMPLE_CODE)
    assert 0 <= result.maintainability_index <= 100


def test_analyse_empty_source():
    result = analyse("")
    assert isinstance(result, CodeMetrics)
    assert result.loc >= 0


def test_analyse_fallback_without_radon(monkeypatch):
    """Should return a valid result even when radon import fails."""
    import builtins
    real_import = builtins.__import__

    def mock_import(name, *args, **kwargs):
        if name.startswith("radon"):
            raise ImportError("radon not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", mock_import)
    result = analyse(SIMPLE_CODE)
    assert isinstance(result, CodeMetrics)
    assert not result.radon_available


# ── review/reviewer.py (upgraded) ────────────────────────────────────────────

def test_reviewer_no_api_key_returns_result(monkeypatch):
    monkeypatch.setattr("config.settings.anthropic_api_key", "")
    result = Reviewer().review(SIMPLE_CODE, "python")
    assert isinstance(result, ReviewResult)
    assert result.summary
    assert result.score == 0 or isinstance(result.score, int)


def test_reviewer_result_has_metrics_for_python(monkeypatch):
    monkeypatch.setattr("config.settings.anthropic_api_key", "")
    result = Reviewer().review(SIMPLE_CODE, "python")
    assert result.metrics is not None
    assert result.metrics.loc >= 1


def test_reviewer_result_no_metrics_for_non_python(monkeypatch):
    monkeypatch.setattr("config.settings.anthropic_api_key", "")
    result = Reviewer().review("console.log('hi')", "javascript")
    assert result.metrics is None


def test_reviewer_parse_valid_json():
    reviewer = Reviewer()
    raw = json.dumps({
        "summary": "Looks good.",
        "risk": "low",
        "score": 9,
        "issues": [
            {"line": 5, "severity": "warning", "message": "unused var", "suggestion": "remove it"}
        ],
    })
    result = reviewer._parse(raw, None)
    assert result.score == 9
    assert result.risk == "low"
    assert len(result.issues) == 1
    assert result.issues[0].severity == "warning"


def test_reviewer_parse_invalid_json_falls_back():
    reviewer = Reviewer()
    result = reviewer._parse("This is not JSON at all", None)
    assert isinstance(result, ReviewResult)
    assert result.summary


def test_reviewer_parse_markdown_fenced_json():
    reviewer = Reviewer()
    raw = '```json\n{"summary":"ok","risk":"low","score":7,"issues":[]}\n```'
    result = reviewer._parse(raw, None)
    assert result.score == 7


def test_review_result_to_dict():
    r = ReviewResult(summary="ok", findings=[], risk="low", score=8)
    d = r.to_dict()
    assert d["score"] == 8
    assert d["risk"] == "low"


def test_issue_dataclass():
    issue = Issue(line=10, severity="error", message="null deref", suggestion="add None check")
    assert issue.line == 10
    assert issue.severity == "error"


# ── utils/telemetry.py ────────────────────────────────────────────────────────

def test_span_decorator_runs_function():
    results = []

    @span("test_fn")
    def add(a, b):
        results.append(a + b)
        return a + b

    assert add(2, 3) == 5
    assert results == [5]


def test_span_decorator_propagates_exception():
    @span("fail_fn")
    def bad():
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        bad()


def test_span_context_manager():
    outputs = []
    with span.start("ctx_test", key="val") as s:
        time.sleep(0.01)
        s.set(result=42)
        outputs.append(42)
    assert outputs == [42]


def test_span_context_manager_exception():
    with pytest.raises(RuntimeError):
        with span.start("ctx_fail"):
            raise RuntimeError("context error")


# ── utils/llm_client.py ───────────────────────────────────────────────────────

def test_llm_client_routes_to_anthropic(monkeypatch, tmp_path):
    from utils import llm_client as lc
    from utils.cache import LLMCache

    monkeypatch.setattr("config.settings.anthropic_api_key", "sk-test")
    isolated_cache = LLMCache(cache_dir=tmp_path)
    mock_resp = MagicMock()
    mock_resp.content = [MagicMock(type="text", text="hello")]
    mock_resp.usage.input_tokens = 10
    mock_resp.usage.output_tokens = 5

    with patch("anthropic.Anthropic") as MockClient:
        MockClient.return_value.messages.create.return_value = mock_resp
        result = lc.generate("test prompt", model="claude-3-5-sonnet-latest", cache=isolated_cache)

    assert result.provider == "anthropic"
    assert result.text == "hello"


def test_llm_client_routes_to_openai(monkeypatch, tmp_path):
    from utils import llm_client as lc
    from utils.cache import LLMCache

    monkeypatch.setattr("config.settings.openai_api_key", "sk-openai-test")
    isolated_cache = LLMCache(cache_dir=tmp_path)

    choice = MagicMock()
    choice.message.content = "openai response"
    mock_resp = MagicMock()
    mock_resp.choices = [choice]
    mock_resp.usage.prompt_tokens = 8
    mock_resp.usage.completion_tokens = 4

    with patch("openai.OpenAI") as MockClient:
        MockClient.return_value.chat.completions.create.return_value = mock_resp
        result = lc.generate("test prompt", model="gpt-4o", cache=isolated_cache)

    assert result.provider == "openai"
    assert result.text == "openai response"


def test_llm_client_unknown_model_raises():
    from utils import llm_client as lc
    with pytest.raises(ValueError, match="Unknown model"):
        lc.generate("prompt", model="unknown-llm-xyz")


def test_llm_client_cache_hit(tmp_path, monkeypatch):
    from utils import llm_client as lc
    from utils.cache import LLMCache

    monkeypatch.setattr("config.settings.cache_dir", tmp_path)
    cache = LLMCache(cache_dir=tmp_path)
    cache.set("cached_prompt", "", "claude-3-5-sonnet-latest", "cached response")

    result = lc.generate("cached_prompt", model="claude-3-5-sonnet-latest", cache=cache)
    assert result.provider == "cached"
    assert result.text == "cached response"


# ── evals/compare.py ─────────────────────────────────────────────────────────

def test_compare_result_dataclass():
    from evals.compare import CompareResult, ModelResult
    mr = ModelResult("claude-test", "anthropic", 0.7, 10, 7, 0.05, 1.2, "v1")
    cr = CompareResult([mr], 10, "2026-01-01T00:00:00Z", "claude-test", 0.0)
    assert cr.winner == "claude-test"
    assert cr.margin_pp == 0.0


def test_render_markdown_table():
    from evals.compare import CompareResult, ModelResult, render_markdown_table
    rows = [
        ModelResult("claude-test", "anthropic", 0.71, 10, 7, 0.05, 1.2, "v1"),
        ModelResult("gpt-4o-test", "openai",    0.63, 10, 6, 0.08, 1.5, "v1"),
    ]
    result = CompareResult(rows, 10, "2026-01-01T00:00:00Z", "claude-test", 8.0)
    table = render_markdown_table(result)
    assert "claude-test" in table
    assert "gpt-4o-test" in table
    assert "71.0%" in table or "71%" in table or "0.71" in table
    assert "Winner" in table


def test_save_compare_result(tmp_path, monkeypatch):
    from evals.compare import CompareResult, ModelResult, save_compare_result
    monkeypatch.chdir(tmp_path)
    (tmp_path / "evals" / "results").mkdir(parents=True)
    (tmp_path / "evals" / "leaderboard.json").write_text("[]")

    mr = ModelResult("m", "anthropic", 0.5, 5, 2, 0.01, 1.0, "v1")
    result = CompareResult([mr], 5, "2026-01-01T00:00:00Z", "m", 0.0)
    path = save_compare_result(result)
    assert path.exists()
    data = json.loads(path.read_text())
    assert data["winner"] == "m"
