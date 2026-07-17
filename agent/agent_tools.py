"""LangGraph tool adapter — wraps core capabilities as @tool functions.

These are thin: each just calls the matching function in agent.capabilities.
This is what lets the LangGraph agent PLAN and CHAIN actions autonomously
(read a file → edit it → run tests → review the diff, etc.).

Keep ALL logic in capabilities.py. These wrappers only adapt signatures and
serialize dict results to strings the model can read.
"""

from __future__ import annotations

import json

try:
    from langchain_core.tools import tool
except Exception:
    def tool(fn):  # type: ignore[no-redef]
        fn.name = fn.__name__
        return fn

from agent import capabilities as cap
from agent.planner import render_package_plan
from config import settings
from utils.logger import get_logger
from utils.retry import retry_api

logger = get_logger(__name__)


def _j(obj) -> str:
    """Serialize a dict result for the model."""
    return json.dumps(obj, indent=2, default=str)


# ── Filesystem (read) ─────────────────────────────────────────────────────────
@tool
def read_file(path: str) -> str:
    """Read a file from an indexed repository. Path: '<owner>__<name>/relative/path'."""
    return cap.cap_read_repo_file(path)


@tool
def list_repo_files(subdir: str = "") -> str:
    """List files in indexed repos. No arg lists repo slugs; a slug/subdir lists files."""
    return cap.cap_list_repo_files(subdir)


# ── Filesystem (direct edit) ──────────────────────────────────────────────────
@tool
def edit_file(file_path: str, content: str) -> str:
    """Write content to a file in the current working directory.

    Use this to edit existing files or create new ones. file_path is relative
    to the current working directory. Returns OK or an error message.
    """
    return cap.cap_edit_file(file_path, content)


# ── Filesystem (write) + sandbox ──────────────────────────────────────────────
@tool
def write_and_test(file_path: str, content: str,
                   run_tests_after: bool = True, test_path: str = "",
                   workspace_root: str = "") -> str:
    """Write a file in a workspace and run tests, auto-rolling-back on failure.

    Use this to make code changes safely: the change is kept only if tests pass.
    `workspace_root` defaults to the current working directory — omit it unless
    you need to target a different absolute path.
    """
    return _j(cap.cap_write_and_test(workspace_root, file_path, content,
                                     run_tests_after, test_path))


@tool
def run_tests(test_path: str = "", workspace_root: str = "") -> str:
    """Run the pytest suite in a workspace and return pass/fail and output.

    `workspace_root` defaults to the current working directory — omit it unless
    you need to target a different absolute path.
    """
    return _j(cap.cap_run_tests(workspace_root, test_path))


# ── Retrieval ─────────────────────────────────────────────────────────────────
@tool
def retrieve_context(query: str, k: int = 5, repos: str = "") -> str:
    """Semantic search over indexed code. `repos`=comma-separated labels to scope."""
    return cap.cap_retrieve_context(query, k, repos)


# ── Review ────────────────────────────────────────────────────────────────────
@tool
def review_code(code: str, language: str = "python", context: str = "") -> str:
    """Review code; returns score, risk, and issues as JSON."""
    return _j(cap.cap_review_code(code, language, context))


# ── GitHub ────────────────────────────────────────────────────────────────────
@tool
def index_repo(repo_url: str) -> str:
    """Clone and index a GitHub repository into the shared store."""
    return _j(cap.cap_index_repo(repo_url))


@tool
def review_pr(repo_full_name: str, pr_number: int, suggest_patches: bool = False) -> str:
    """Review a GitHub PR (preview only — never posts). Returns scores and the comment."""
    # NOTE: post is hard-forced False here. Posting is a side-effecting action that
    # should go through the UI with explicit user confirmation, not an autonomous
    # agent tool call.
    return _j(cap.cap_review_pr(repo_full_name, pr_number,
                                suggest_patches=suggest_patches, post=False))


# ── Existing code-gen tools (kept) ────────────────────────────────────────────
@tool
@retry_api()
def generate_code(task: str, language: str = "python") -> str:
    """Generate production-quality code for a programming task."""
    if not settings.anthropic_api_key:
        return f"# stub (no API key)\ndef solution():\n    \"\"\"{task}\"\"\"\n    ..."
    from anthropic import Anthropic

    from prompts.loader import get_system_prompt
    client = Anthropic(api_key=settings.anthropic_api_key)
    msg = client.messages.create(
        model=settings.anthropic_model, max_tokens=2048,
        system=get_system_prompt(),
        messages=[{"role": "user", "content": f"Write {language} code for:\n\n{task}"}],
    )
    text = "\n".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    return text


@tool
def scaffold_package(spec: str, package_name: str = "") -> str:
    """Plan and render a multi-file Python package from a spec."""
    return render_package_plan(spec, package_name or None)


@tool
def project_settings() -> str:
    """Return important runtime settings."""
    return (f"model={settings.anthropic_model}, max_corrections={settings.max_corrections}, "
            f"prompt_version={settings.prompt_version}")


# Full toolset for the agent. Read/search/review/generate are safe to chain;
# write_and_test and run_tests enable autonomous edit-test loops.
TOOLS = [
    retrieve_context,
    read_file,
    edit_file,
    list_repo_files,
    write_and_test,
    run_tests,
    review_code,
    index_repo,
    review_pr,
    generate_code,
    scaffold_package,
    project_settings,
]