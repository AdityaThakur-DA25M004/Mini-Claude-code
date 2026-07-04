"""Shared pytest fixtures — entire suite runs offline without API keys."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from agent.state import AgentState
from retrieval.chunker import CodeChunk
from retrieval.store import VectorStore

# ── Code fixtures ─────────────────────────────────────────────────────────────

@pytest.fixture
def sample_code_python() -> str:
    return (
        "def add(a: int, b: int) -> int:\n"
        "    return a + b\n\n"
        "class Box:\n"
        "    def __init__(self, value: int) -> None:\n"
        "        self.value = value\n\n"
        "    def double(self) -> int:\n"
        "        return self.value * 2\n"
    )


@pytest.fixture
def sample_code_bad() -> str:
    """Code with a deliberate divide-by-zero bug for self-correction tests."""
    return "def divide(a, b):\n    return a / b\n"


# ── State fixtures ────────────────────────────────────────────────────────────

@pytest.fixture
def sample_state() -> AgentState:
    return {
        "messages": [{"role": "user", "content": "Write a hello world function."}],
        "correction_count": 0,
        "language": "python",
        "rag_context": "",
        "exec_history": [],
        "session_id": "test-session",
    }


# ── Chunk / store fixtures ────────────────────────────────────────────────────

@pytest.fixture
def sample_chunk() -> CodeChunk:
    return CodeChunk(
        text="def add(a: int, b: int) -> int:\n    return a + b",
        start_line=1,
        end_line=2,
        chunk_type="function",
        file_path="sample.py",
        language="python",
    )


@pytest.fixture
def tmp_store(sample_chunk: CodeChunk, tmp_path: Path) -> VectorStore:
    """Pre-loaded VectorStore persisted to tmp_path for load/save tests."""
    store = VectorStore()
    store.add([sample_chunk])
    store.save(tmp_path / "store.pkl")
    return store


# ── LLM mock fixtures ─────────────────────────────────────────────────────────

@pytest.fixture
def mock_anthropic_message() -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = "def solution():\n    return 42\n"
    msg = MagicMock()
    msg.content = [block]
    return msg


@pytest.fixture
def mock_llm(mock_anthropic_message: MagicMock) -> Generator[MagicMock, None, None]:
    """Patch anthropic.Anthropic so no real API calls are made."""
    with patch("anthropic.Anthropic") as MockClient:
        instance = MockClient.return_value
        instance.messages.create.return_value = mock_anthropic_message
        yield instance


@pytest.fixture
def mock_chat_anthropic() -> Generator[MagicMock, None, None]:
    """Patch langchain_anthropic.ChatAnthropic used inside agent/nodes.py."""
    resp = MagicMock()
    resp.content = "def solution():\n    return 42\n"
    resp.tool_calls = []
    with patch("langchain_anthropic.ChatAnthropic") as MockChat:
        MockChat.return_value.bind_tools.return_value.invoke.return_value = resp
        yield MockChat


# ── GitHub mock fixtures ──────────────────────────────────────────────────────

@pytest.fixture
def mock_github_file() -> MagicMock:
    f = MagicMock()
    f.filename = "src/main.py"
    f.patch = "@@ -1,3 +1,4 @@\n def hello():\n-    pass\n+    return 'hello'\n"
    return f


@pytest.fixture
def mock_github_repo(mock_github_file: MagicMock) -> Generator[MagicMock, None, None]:
    """Patch PyGitHub so no real GitHub API calls are made."""
    with patch("github.Github") as MockGithub:
        gh = MockGithub.return_value
        repo = gh.get_repo.return_value
        pull = repo.get_pull.return_value
        pull.get_files.return_value = [mock_github_file]
        yield gh


# ── Cache / filesystem fixtures ───────────────────────────────────────────────

@pytest.fixture
def tmp_cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect the LLM disk cache to a temp directory for test isolation."""
    cache = tmp_path / ".cache" / "llm"
    cache.mkdir(parents=True)
    monkeypatch.setattr("config.settings.cache_dir", cache)
    return cache
