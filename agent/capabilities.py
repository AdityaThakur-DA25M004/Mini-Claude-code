"""Core agent capabilities — the single source of truth.

Each function here is a plain Python callable with simple JSON-friendly
arguments and return values. They contain ALL the logic and ALL the safety
checks. Two thin adapters expose them:

  - agent/agent_tools.py  → wraps these as LangGraph @tool functions
  - mcp_server.py         → wraps these as MCP tools

Nothing else should reimplement this logic. Add a capability once, here, and
both the in-app agent and external MCP clients get it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.historian.bus import get_event_bus
from agent.historian.context import get_session_id
from agent.historian.events import Event, EventType
from utils.logger import get_logger

logger = get_logger(__name__)


def _emit(tool_name: str, event_type: EventType, **metadata: object) -> None:
    """Publish an event to the global bus. Failures are logged, never raised."""
    try:
        get_event_bus().publish(Event(
            session_id=get_session_id(),
            tool_name=tool_name,
            event_type=event_type,
            metadata=dict(metadata),
        ))
    except Exception as exc:
        logger.warning("event_emit_failed", tool=tool_name, error=str(exc))


# ── Path resolution (shared) ──────────────────────────────────────────────────
def _project_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "repo_index").exists() or (candidate / "config.py").exists():
            return candidate
    return here.parent


_ROOT = _project_root()
_INDEX_DIR = _ROOT / "repo_index"
_STORE_PATH = _INDEX_DIR / "store.pkl"
_SOURCES_DIR = (_INDEX_DIR / "sources").resolve()

# Vector store cache keyed on the index file's mtime (reload on re-index)
_vector_store = None
_vs_mtime: float | None = None


def _get_store():
    global _vector_store, _vs_mtime
    if not _STORE_PATH.exists():
        return None
    mtime = _STORE_PATH.stat().st_mtime
    if _vector_store is not None and _vs_mtime == mtime:
        return _vector_store
    from retrieval.store import VectorStore
    _vector_store = VectorStore.load(str(_STORE_PATH))
    _vs_mtime = mtime
    return _vector_store


def _resolve_in_sources(path: str) -> tuple[Path | None, str]:
    """Resolve a path inside repo_index/sources/, confined to it."""
    if not _SOURCES_DIR.exists():
        return None, "No repository is indexed."
    raw = Path(path)
    candidate = (raw if raw.is_absolute() else (_SOURCES_DIR / raw)).resolve()
    try:
        candidate.relative_to(_SOURCES_DIR)
    except ValueError:
        return None, f"'{path}' is outside the indexed repositories."
    return candidate, ""


def _list_indexed_repo_slugs() -> list[str]:
    if not _SOURCES_DIR.exists():
        return []
    return sorted(p.name for p in _SOURCES_DIR.iterdir() if p.is_dir())


# ═══════════════════════════════════════════════════════════════════════════════
# FILESYSTEM (read) — sandboxed to indexed repo sources
# ═══════════════════════════════════════════════════════════════════════════════
def cap_read_repo_file(path: str) -> str:
    """Read a UTF-8 text file.

    Tries CWD first (for local task repos), then falls back to the indexed
    repo store (path format: '<owner>__<name>/relative/path').
    """
    # CWD fallback — used when agent is chdir'd into a task repository
    cwd_candidate = (Path.cwd() / path).resolve()
    if cwd_candidate.is_file():
        try:
            content = cwd_candidate.read_text(encoding="utf-8")
            _emit("read_file", EventType.FileRead, path=path, size=len(content))
            return content
        except UnicodeDecodeError:
            _emit("read_file", EventType.Error, path=path, error="not UTF-8")
            return f"Error: '{path}' is not a UTF-8 text file."

    # Indexed repo store fallback
    candidate, err = _resolve_in_sources(path)
    if err or candidate is None:
        _emit("read_file", EventType.Error, path=path, error=err)
        return f"Error: {err}"
    if not candidate.exists() or not candidate.is_file():
        repos = _list_indexed_repo_slugs()
        hint = f" Indexed repos: {', '.join(repos)}" if repos else ""
        _emit("read_file", EventType.Error, path=path, error="file not found")
        return f"Error: file not found: {path}.{hint}"
    if candidate.stat().st_size > 500_000:
        _emit("read_file", EventType.Error, path=path, error="file too large")
        return f"Error: file too large: {candidate.stat().st_size} bytes"
    try:
        content = candidate.read_text(encoding="utf-8")
        _emit("read_file", EventType.FileRead, path=path, size=len(content))
        return content
    except UnicodeDecodeError:
        _emit("read_file", EventType.Error, path=path, error="not UTF-8")
        return f"Error: '{path}' is not a UTF-8 text file."


def cap_list_repo_files(subdir: str = "") -> str:
    """List files in indexed repos. No arg → list repo slugs; slug/subdir → files."""
    if not _SOURCES_DIR.exists():
        return "No repository is indexed."
    if not subdir:
        repos = _list_indexed_repo_slugs()
        return ("Indexed repositories (use as path prefixes):\n" + "\n".join(repos)
                if repos else "(no repositories indexed)")
    base, err = _resolve_in_sources(subdir)
    if err or base is None:
        return f"Error: {err}"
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


# ═══════════════════════════════════════════════════════════════════════════════
# FILESYSTEM (direct edit) — write a file in the current working directory
# ═══════════════════════════════════════════════════════════════════════════════
def cap_edit_file(file_path: str, content: str) -> str:
    """Write *content* to *file_path* (relative to CWD). Creates parent dirs.

    Confined to CWD — path traversal (../) is rejected.
    Returns a short status string.
    """
    cwd = Path.cwd().resolve()
    target = (cwd / file_path).resolve()
    try:
        target.relative_to(cwd)
    except ValueError:
        err = f"'{file_path}' resolves outside the working directory."
        _emit("edit_file", EventType.Error, path=file_path, error=err)
        return f"Error: {err}"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        _emit("edit_file", EventType.FileWrite, path=file_path, size=len(content))
        return f"OK: wrote {len(content)} chars to {file_path}"
    except Exception as exc:
        _emit("edit_file", EventType.Error, path=file_path, error=str(exc))
        return f"Error: {exc}"


# ═══════════════════════════════════════════════════════════════════════════════
# FILESYSTEM (write) — sandboxed editing in a Workspace, gated by tests
# ═══════════════════════════════════════════════════════════════════════════════
def _normalize_workspace_root(workspace_root: str) -> str:
    """Resolve the agent-supplied ``workspace_root`` to a real directory.

    The agent always runs chdir'd into its working directory (the benchmark
    executor and evaluation runner do this, and the prompt tells the model that
    directory), so ``edit_file`` writes relative to cwd. A *relative*
    ``workspace_root`` invented by the model — e.g. ``"repository"`` — is
    therefore redundant, and joining it blindly produces a phantom
    ``<cwd>/repository`` that ``Workspace`` silently ``mkdir``s. Tests then run
    in that empty directory (pytest exit 4, zero collected) while edits land in
    cwd, so the agent never sees a pass and thrashes. We honour only an absolute
    path to an existing directory; everything else resolves to cwd.
    """
    if workspace_root:
        candidate = Path(workspace_root)
        if candidate.is_absolute() and candidate.is_dir():
            return str(candidate)
    return str(Path.cwd())



def cap_write_and_test(
    workspace_root: str,
    file_path: str,
    content: str,
    run_tests_after: bool = True,
    test_path: str = "",
) -> dict[str, Any]:
    """Write a file in a workspace, optionally run tests, auto-rollback on failure.

    Returns a dict: {written, tests_run, passed, rolled_back, summary, output}.
    This is the same propose → apply → test → keep/rollback flow the Files tab
    uses, exposed as one call.
    """
    from agent.workspace.patcher import Workspace
    from agent.workspace.test_runner import apply_patch_and_test

    ws = Workspace(_normalize_workspace_root(workspace_root))
    proposal = ws.propose_patch({file_path: content}, summary=f"Edit {file_path}")

    if not run_tests_after:
        written = ws.apply(proposal)
        ws.clear_backups()
        _emit("write_file", EventType.FileWrite, file=file_path, tests_run=False)
        return {
            "written": written, "tests_run": False, "passed": None,
            "rolled_back": False, "summary": f"Wrote {file_path} (tests skipped)",
            "output": "",
        }

    result, written, rolled = apply_patch_and_test(ws, proposal, test_path=test_path)
    _emit("apply_patch", EventType.PatchApplied,
          file=file_path, passed=result.passed, rolled_back=rolled)
    return {
        "written": written,
        "tests_run": True,
        "passed": result.passed,
        "rolled_back": rolled,
        "summary": result.summary,
        "output": (result.stdout or result.stderr)[-2000:],
    }


# ═══════════════════════════════════════════════════════════════════════════════
# SANDBOX — run the test suite without editing
# ═══════════════════════════════════════════════════════════════════════════════
def cap_run_tests(workspace_root: str, test_path: str = "") -> dict[str, Any]:
    """Run pytest in a workspace and return the result."""
    from agent.workspace.test_runner import run_tests
    workspace_root = _normalize_workspace_root(workspace_root)
    r = run_tests(workspace_root, test_path)
    _emit("run_tests", EventType.TestRun,
          workspace=workspace_root, test_path=test_path,
          passed=r.passed, exit_code=r.exit_code, duration_s=r.duration_s)
    return {
        "passed": r.passed,
        "exit_code": r.exit_code,
        "duration_s": r.duration_s,
        "timed_out": getattr(r, "timed_out", False),
        "output": (r.stdout or r.stderr)[-2000:],
    }


# ═══════════════════════════════════════════════════════════════════════════════
# RETRIEVAL — semantic search over the shared multi-repo index
# ═══════════════════════════════════════════════════════════════════════════════
def cap_retrieve_context(query: str, k: int = 5, repos: str = "") -> str:
    """Semantic search over the indexed code. `repos` = comma-separated labels
    to scope; empty = all repos."""
    store = _get_store()
    if store is None:
        return "No repository index found."
    repo_filter = [r.strip() for r in repos.split(",") if r.strip()] or None
    chunks = store.search(query, k=k, repos=repo_filter)
    _emit("search_repository", EventType.RepositorySearch,
          query=query, k=k, repos=repos, results=len(chunks))
    if not chunks:
        return "No relevant context found."
    return "\n\n".join(
        f"--- [{getattr(c, 'repo', '?')}] {c.file_path}:{c.start_line}-{c.end_line} "
        f"({c.chunk_type}) ---\n{c.text}"
        for c in chunks
    )


# ═══════════════════════════════════════════════════════════════════════════════
# CODE REVIEW
# ═══════════════════════════════════════════════════════════════════════════════
def cap_review_code(code: str, language: str = "python", context: str = "") -> dict[str, Any]:
    """Review a snippet of code; return score, risk, issues, and cost."""
    from review.reviewer import Reviewer
    reviewer = Reviewer()
    r = reviewer.review(code, language=language, context=context)
    _emit("review_code", EventType.ReviewRun,
          language=language, score=r.score, risk=r.risk,
          issues_count=len(r.issues))
    return {
        "score": r.score,
        "risk": r.risk,
        "summary": r.summary,
        "issues": [
            {"line": i.line, "severity": i.severity, "message": i.message,
             "suggestion": i.suggestion}
            for i in r.issues
        ],
        "cost_usd": getattr(reviewer, "last_cost", 0.0),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# GITHUB — index a repo, review a PR
# ═══════════════════════════════════════════════════════════════════════════════
def cap_index_repo(repo_url: str) -> dict[str, Any]:
    """Clone + index a GitHub repo into the shared store. Non-destructive."""
    from github_integration.repo_loader import add_repo_to_index, repo_label
    store = add_repo_to_index(repo_url, index_dir=str(_INDEX_DIR))
    return {
        "indexed_repo": repo_label(repo_url),
        "total_chunks": store.size(),
        "repos": store.repos() if hasattr(store, "repos") else [],
    }


def cap_review_pr(
    repo_full_name: str,
    pr_number: int,
    suggest_patches: bool = False,
    post: bool = False,
) -> dict[str, Any]:
    """Review a GitHub PR. post=False (default) is preview-only — no public write.

    SAFETY: posting is opt-in. External MCP clients should default post=False.
    """
    from github_integration.pr_bot import PRReviewBot
    bot = PRReviewBot()
    result = bot.run(repo_full_name, int(pr_number),
                     suggest_patches=suggest_patches, post=post)
    return {
        "repo": repo_full_name,
        "pr_number": pr_number,
        "files_reviewed": len(result.files),
        "avg_score": result.avg_score,
        "overall_risk": result.overall_risk,
        "posted": result.posted,
        "comment_url": result.comment_url,
        "comment_body": result.comment_body,
        "cost_usd": getattr(result, "cost_usd", 0.0),
    }


# Registry used by both adapters to enumerate capabilities uniformly.
CAPABILITIES = {
    "read_repo_file": cap_read_repo_file,
    "list_repo_files": cap_list_repo_files,
    "edit_file": cap_edit_file,
    "write_and_test": cap_write_and_test,
    "run_tests": cap_run_tests,
    "retrieve_context": cap_retrieve_context,
    "review_code": cap_review_code,
    "index_repo": cap_index_repo,
    "review_pr": cap_review_pr,
}