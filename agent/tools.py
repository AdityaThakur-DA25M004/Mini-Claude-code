"""Tool functions exposed to the coding agent."""

from __future__ import annotations

import os
from pathlib import Path

try:
    from langchain_core.tools import tool
except Exception:
    def tool(fn):  # type: ignore[no-redef]
        fn.name = fn.__name__
        return fn

from config import settings
from agent.planner import render_package_plan
from utils.logger import get_logger
from utils.retry import retry_api

logger = get_logger(__name__)


# ── Index / repo path resolution ──────────────────────────────────────────────
def _project_root() -> Path:
    """Find project root by walking up for a known marker.

    Avoids depending on the CWD that `streamlit run` happened to be launched
    from — that CWD dependence is what let read_file wander into the wrong repo.
    """
    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "repo_index").exists() or (candidate / "config.py").exists():
            return candidate
    return here.parent.parent


_ROOT = _project_root()
_INDEX_DIR = _ROOT / "repo_index"
_STORE_PATH = _INDEX_DIR / "store.pkl"
_SOURCES_DIR = (_INDEX_DIR / "sources").resolve()

# Cache the loaded store BUT key it on the file's mtime, so re-indexing a new
# repo invalidates the cache instead of serving stale vectors.
_vector_store = None
_vector_store_mtime: float | None = None


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        return "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:]).strip()
    return text


def _get_vector_store():
    """Load the indexed vector store, reloading if the index file changed."""
    global _vector_store, _vector_store_mtime
    if not _STORE_PATH.exists():
        return None
    mtime = _STORE_PATH.stat().st_mtime
    if _vector_store is not None and _vector_store_mtime == mtime:
        return _vector_store
    from retrieval.store import VectorStore

    _vector_store = VectorStore.load(str(_STORE_PATH))
    _vector_store_mtime = mtime
    logger.info("vector_store_loaded", path=str(_STORE_PATH), mtime=mtime)
    return _vector_store


@tool
@retry_api()
def generate_code(task: str, language: str = "python") -> str:
    """Generate production-quality code for a programming task."""

    logger.info("tool_generate_code", language=language)
    if not settings.anthropic_api_key:
        return (
            "# ANTHROPIC_API_KEY not configured; local stub\n"
            "def solution():\n"
            f"    \"\"\"{task}\"\"\"\n"
            "    raise NotImplementedError\n"
        )

    from anthropic import Anthropic
    from agent.prompts import get_system_prompt

    client = Anthropic(api_key=settings.anthropic_api_key)
    system = get_system_prompt()
    msg = client.messages.create(
        model=settings.anthropic_model,
        max_tokens=2048,
        system=system,
        messages=[{"role": "user", "content": f"Write {language} code for:\n\n{task}"}],
    )
    text = "\n".join(block.text for block in msg.content if getattr(block, "type", "") == "text")
    return _strip_fences(text)


@tool
def scaffold_package(spec: str, package_name: str = "") -> str:
    """Plan and render a multi-file Python package from a natural-language spec."""

    logger.info("tool_scaffold_package", package_name=package_name or "<auto>")
    return render_package_plan(spec, package_name or None)


def _resolve_in_sources(path: str) -> tuple[Path | None, str]:
    """Resolve a path inside repo_index/sources/, confined to it.

    Accepts 'slug/relative/file' or 'owner/name/relative/file' style paths.
    Returns (resolved_path or None, error_message).
    """
    if not _SOURCES_DIR.exists():
        return None, (
            "Error: no repository is indexed. Index a repository from the "
            "Repository tab first, then ask again."
        )
    raw = Path(path)
    candidate = (raw if raw.is_absolute() else (_SOURCES_DIR / raw)).resolve()
    try:
        candidate.relative_to(_SOURCES_DIR)
    except ValueError:
        return None, (
            f"Error: '{path}' is outside the indexed repositories. "
            "Use a path like '<owner>__<name>/relative/file'."
        )
    return candidate, ""


def _list_indexed_repos() -> list[str]:
    """Return the source slug directories currently indexed."""
    if not _SOURCES_DIR.exists():
        return []
    return sorted(p.name for p in _SOURCES_DIR.iterdir() if p.is_dir())


@tool
def read_file(path: str) -> str:
    """Read a UTF-8 text file from an INDEXED REPOSITORY.

    Path format: '<repo_slug>/relative/path' where repo_slug is like
    'owner__name'. The path is confined to repo_index/sources/ so the agent
    cannot read the host project's own files.
    """
    logger.info("tool_read_file", path=path)
    candidate, err = _resolve_in_sources(path)
    if err:
        return err

    if not candidate.exists() or not candidate.is_file():
        repos = _list_indexed_repos()
        hint = f" Indexed repos: {', '.join(repos)}" if repos else ""
        return f"Error: file not found: {path}.{hint}"
    if candidate.stat().st_size > 500_000:
        return f"Error: file too large: {candidate.stat().st_size} bytes"
    try:
        return candidate.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return f"Error: '{path}' is not a UTF-8 text file."


@tool
def list_repo_files(subdir: str = "") -> str:
    """List files in the indexed repositories.

    With no argument, lists the indexed repo slugs. With a slug or slug/subdir,
    lists files within that repository.
    """
    logger.info("tool_list_repo_files", subdir=subdir)
    if not _SOURCES_DIR.exists():
        return "Error: no repository is indexed."

    if not subdir:
        repos = _list_indexed_repos()
        if not repos:
            return "(no repositories indexed)"
        return "Indexed repositories (use these as path prefixes):\n" + "\n".join(repos)

    base, err = _resolve_in_sources(subdir)
    if err:
        return err
    if not base.exists():
        return f"Error: path not found: {subdir}"
    out = []
    for p in sorted(base.rglob("*")):
        if ".git" in p.parts or p.is_dir():
            continue
        try:
            out.append(str(p.relative_to(_SOURCES_DIR)))
        except ValueError:
            continue
        if len(out) >= 200:
            out.append("… (truncated)")
            break
    return "\n".join(out) if out else "(no files)"


@tool
def retrieve_context(query: str, k: int = 5, repos: str = "") -> str:
    """Retrieve repository context relevant to a query (semantic search).

    Args:
        query: what to search for.
        k: number of chunks to return.
        repos: optional comma-separated repo labels (e.g. 'owner/name') to
               restrict the search. Empty = search ALL indexed repos.
    """
    logger.info("tool_retrieve_context", query=query, k=k, repos=repos)
    store = _get_vector_store()
    if store is None:
        return "No repository index found. Index a repository from the UI or repo_loader first."
    repo_filter = [r.strip() for r in repos.split(",") if r.strip()] or None
    chunks = store.search(query, k=k, repos=repo_filter)
    if not chunks:
        return "No relevant context found."
    return "\n\n".join(
        f"--- [{getattr(c, 'repo', '?')}] {c.file_path}:{c.start_line}-{c.end_line} ({c.chunk_type}) ---\n{c.text}"
        for c in chunks
    )


@tool
def project_settings() -> str:
    """Return important runtime settings."""

    return (
        f"model={settings.anthropic_model}, max_corrections={settings.max_corrections}, "
        f"timeout={settings.sandbox_timeout_s}s, prompt_version={settings.prompt_version}, "
        f"reranker={settings.enable_reranker}"
    )


TOOLS = [
    generate_code,
    scaffold_package,
    read_file,
    list_repo_files,
    retrieve_context,
    project_settings,
]