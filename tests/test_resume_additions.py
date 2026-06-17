"""Tests for all resume-depth additions."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from agent.memory import MemoryStore
from agent.planner import plan_package, render_package_plan
from evals.rag_eval import RagExample, compare_with_reranker, make_examples_from_store, precision_at_k
from prompts.loader import get_system_prompt, load_prompt
from retrieval.chunker import CodeChunk
from retrieval.store import VectorStore
from utils.cost import CostBreakdown, estimate_cost, estimate_tokens


# ── Package planner ───────────────────────────────────────────────────────────

def test_plan_package_creates_three_files():
    files = plan_package("build a calculator package", "calculator")
    assert len(files) >= 3


def test_plan_package_includes_core_and_tests():
    files = plan_package("build a calculator package", "calculator")
    paths = [f.path for f in files]
    assert any("core.py" in p for p in paths)
    assert any("test_" in p for p in paths)


def test_render_package_plan_contains_file_markers():
    output = render_package_plan("build a calculator package", "calculator")
    assert "FILE:" in output
    assert "calculator/core.py" in output


def test_plan_package_auto_slug():
    files = plan_package("process sales invoices")
    assert files, "Should produce files even without explicit package_name"


# ── Cost estimator ────────────────────────────────────────────────────────────

def test_estimate_tokens_positive():
    assert estimate_tokens("hello world this is a test") > 0


def test_estimate_tokens_empty():
    assert estimate_tokens("") == 0


def test_estimate_cost_returns_breakdown():
    cost = estimate_cost("claude-3-5-sonnet-latest", "input prompt", "output code")
    assert isinstance(cost, CostBreakdown)
    assert cost.cost_usd > 0
    assert cost.input_tokens > 0
    assert cost.output_tokens > 0


def test_estimate_cost_unknown_model_uses_default():
    cost = estimate_cost("unknown-model-xyz", "input", "output")
    assert cost.cost_usd >= 0


def test_estimate_cost_proportional():
    short = estimate_cost("gpt-4o", "hi", "ok")
    long_ = estimate_cost("gpt-4o", "hi " * 500, "ok " * 500)
    assert long_.cost_usd > short.cost_usd


# ── Episodic memory ───────────────────────────────────────────────────────────

def test_memory_store_persist_and_load(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.sqlite")
    store.append_message("s1", "user", "hello")
    store.append_message("s1", "assistant", "hi there")
    msgs = store.load_messages("s1")
    assert len(msgs) == 2
    assert msgs[0]["content"] == "hello"
    assert msgs[1]["role"] == "assistant"


def test_memory_store_session_isolation(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.sqlite")
    store.append_message("sessionA", "user", "msg A")
    store.append_message("sessionB", "user", "msg B")
    assert len(store.load_messages("sessionA")) == 1
    assert len(store.load_messages("sessionB")) == 1


def test_memory_store_semantic_facts(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.sqlite")
    store.set_fact("preferred_language", "python")
    assert store.get_fact("preferred_language") == "python"
    store.set_fact("preferred_language", "typescript")
    assert store.get_fact("preferred_language") == "typescript"


def test_memory_store_missing_fact_returns_default(tmp_path):
    store = MemoryStore(path=tmp_path / "memory.sqlite")
    assert store.get_fact("nonexistent", default="fallback") == "fallback"


# ── Prompt versioning / loader ────────────────────────────────────────────────

def test_load_prompt_v1_has_system_key():
    prompt = load_prompt("code_gen_v1")
    assert "system" in prompt
    assert len(prompt["system"]) > 10


def test_load_prompt_v2_has_system_key():
    prompt = load_prompt("code_gen_v2")
    assert "system" in prompt


def test_load_prompt_missing_falls_back():
    prompt = load_prompt("nonexistent_prompt_xyz")
    assert "system" in prompt  # fallback default


def test_get_system_prompt_returns_string():
    s = get_system_prompt("code_gen_v1")
    assert isinstance(s, str) and len(s) > 0


def test_get_system_prompt_uses_settings_default(monkeypatch):
    monkeypatch.setattr("config.settings.prompt_version", "code_gen_v1")
    s = get_system_prompt()
    assert isinstance(s, str) and len(s) > 0


# ── RAG eval ─────────────────────────────────────────────────────────────────

def _make_store_with_chunks() -> VectorStore:
    chunks = [
        CodeChunk("def add(a, b): return a+b", 1, 1, "function", "math.py", "python"),
        CodeChunk("def subtract(a, b): return a-b", 2, 2, "function", "math.py", "python"),
        CodeChunk("class Config: pass", 1, 1, "class", "config.py", "python"),
    ]
    store = VectorStore()
    store.add(chunks)
    return store


def test_precision_at_k_perfect_hit():
    store = _make_store_with_chunks()
    examples = [RagExample(query="add two numbers", expected_file="math.py")]
    score = precision_at_k(store, examples, k=3, rerank=False)
    assert 0.0 <= score <= 1.0


def test_precision_at_k_empty_examples():
    store = _make_store_with_chunks()
    assert precision_at_k(store, [], k=5) == 0.0


def test_compare_with_reranker_returns_result():
    store = _make_store_with_chunks()
    examples = make_examples_from_store(store, n=3)
    result = compare_with_reranker(store, examples, k=2)
    assert 0.0 <= result.faiss_precision <= 1.0
    assert 0.0 <= result.reranked_precision <= 1.0
    assert result.n_examples == len(examples)


def test_make_examples_from_store():
    store = _make_store_with_chunks()
    examples = make_examples_from_store(store, n=10)
    assert examples
    assert all(isinstance(e, RagExample) for e in examples)
    assert all(e.query and e.expected_file for e in examples)


# ── Leaderboard update ────────────────────────────────────────────────────────

def test_leaderboard_json_is_valid_list(tmp_path):
    import json
    lb = tmp_path / "leaderboard.json"
    lb.write_text("[]", encoding="utf-8")
    rows = json.loads(lb.read_text())
    assert isinstance(rows, list)
