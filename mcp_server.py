"""MCP server — exposes Mini Claude Code's capabilities to external MCP clients.

Run it:
    pip install "mcp[cli]"
    python mcp_server.py              # stdio transport (for Claude Desktop etc.)

Register with Claude Desktop by adding to claude_desktop_config.json:
    {
      "mcpServers": {
        "mini-claude-code": {
          "command": "python",
          "args": ["C:\\\\path\\\\to\\\\New_project_resume_ready\\\\mcp_server.py"]
        }
      }
    }

Every tool here is a thin wrapper over agent.capabilities — the SAME functions
the in-app LangGraph agent uses. No logic is duplicated.

SAFETY NOTES:
  - review_pr is exposed PREVIEW-ONLY (never posts to GitHub). Posting is a
    side-effecting public action and is intentionally not exposed to external
    clients.
  - File reads/writes are sandboxed inside capabilities.py (repo sources and the
    given workspace root). The server adds no new filesystem reach.
"""

from __future__ import annotations

import json
from typing import Any

try:
    from mcp.server.fastmcp import FastMCP
except Exception as exc:  # pragma: no cover
    raise SystemExit(
        "The 'mcp' package is required. Install with: pip install \"mcp[cli]\"\n"
        f"Import error: {exc}"
    ) from exc

from agent import capabilities as cap
from agent.historian.instance import get_historian

mcp = FastMCP("mini-claude-code")


def _j(obj: Any) -> str:
    return json.dumps(obj, indent=2, default=str)


# ── Retrieval ─────────────────────────────────────────────────────────────────
@mcp.tool()
def retrieve_context(query: str, k: int = 5, repos: str = "") -> str:
    """Semantic search over indexed repositories.

    Args:
        query: what to search for.
        k: number of code chunks to return.
        repos: comma-separated repo labels (owner/name) to scope; empty = all.
    """
    return cap.cap_retrieve_context(query, k, repos)


# ── Filesystem (read) ─────────────────────────────────────────────────────────
@mcp.tool()
def read_repo_file(path: str) -> str:
    """Read a file from an indexed repository.

    Args:
        path: '<owner>__<name>/relative/path'. Sandboxed to indexed sources.
    """
    return cap.cap_read_repo_file(path)


@mcp.tool()
def list_repo_files(subdir: str = "") -> str:
    """List files in indexed repos. Empty arg lists repo slugs; slug/subdir lists files."""
    return cap.cap_list_repo_files(subdir)


# ── Filesystem (write) + sandbox ──────────────────────────────────────────────
@mcp.tool()
def write_and_test(workspace_root: str, file_path: str, content: str,
                   run_tests_after: bool = True, test_path: str = "") -> str:
    """Write a file in a workspace and run tests; auto-rollback on failure.

    The change is kept only if tests pass. Returns JSON with written paths,
    pass/fail, rollback status, and test output.
    """
    return _j(cap.cap_write_and_test(workspace_root, file_path, content,
                                     run_tests_after, test_path))


@mcp.tool()
def run_tests(workspace_root: str, test_path: str = "") -> str:
    """Run the pytest suite in a workspace. Returns JSON with pass/fail and output."""
    return _j(cap.cap_run_tests(workspace_root, test_path))


# ── Review ────────────────────────────────────────────────────────────────────
@mcp.tool()
def review_code(code: str, language: str = "python", context: str = "") -> str:
    """Review a code snippet. Returns JSON: score, risk, issues, cost."""
    return _j(cap.cap_review_code(code, language, context))


# ── GitHub ────────────────────────────────────────────────────────────────────
@mcp.tool()
def index_repo(repo_url: str) -> str:
    """Clone and index a GitHub repository into the shared store (non-destructive)."""
    return _j(cap.cap_index_repo(repo_url))


@mcp.tool()
def review_pr(repo_full_name: str, pr_number: int, suggest_patches: bool = False) -> str:
    """Review a GitHub PR — PREVIEW ONLY, never posts.

    Args:
        repo_full_name: 'owner/repo'.
        pr_number: the PR number.
        suggest_patches: also generate per-file improvement suggestions.
    Returns JSON with per-file scores, overall risk, and the full comment body.
    """
    return _j(cap.cap_review_pr(repo_full_name, pr_number,
                               suggest_patches=suggest_patches, post=False))


# ── Historian MCP ─────────────────────────────────────────────────────────────
# 5 tools per docs/mcp_architecture.md: summary, timeline, why_changed, resume,
# feature_progress.
#
# Deferred (see docs/historian.md "Future Extensions"):
#   - get_last_changes: trivial subset of timeline output.
#   - architecture_decisions: requires the Historian to infer architectural
#     significance, which violates the core rule that it never fabricates
#     reasons. May be revisited if tools start emitting explicit ADR events.


@mcp.tool()
def summary(session_id: str = "default") -> str:
    """Get the latest development summary for a session.

    Returns a facts-only summary of coding activity: modified files, test
    results, search/review counts, and errors.
    """
    return get_historian().get_summary(session_id=session_id)


@mcp.tool()
def timeline(session_id: str = "default", limit: int = 50) -> str:
    """Get a chronological timeline of coding events.

    Args:
        session_id: session to query.
        limit: max events to return.
    """
    return _j(get_historian().timeline(session_id=session_id, limit=limit))


@mcp.tool()
def why_changed(file_path: str, session_id: str = "default") -> str:
    """Answer 'Why was <file> modified?' using recorded event metadata.

    Returns only explicitly stated reasons. If no reason was recorded by
    the tool that made the change, says so plainly — never infers.
    """
    return get_historian().why_changed(file_path, session_id=session_id)


@mcp.tool()
def resume(session_id: str = "default") -> str:
    """Get a resume packet for continuing work on a session.

    Returns: summary, modified files, open issues, recent timeline, and
    total event count.
    """
    return _j(get_historian().resume(session_id=session_id))


@mcp.tool()
def feature_progress(session_id: str = "default") -> str:
    """Get progress metrics for the current session.

    Returns: files modified, tests passed/failed, searches, reviews, errors.
    """
    return _j(get_historian().feature_progress(session_id=session_id))


if __name__ == "__main__":
    # stdio transport — the standard for desktop MCP clients
    mcp.run()