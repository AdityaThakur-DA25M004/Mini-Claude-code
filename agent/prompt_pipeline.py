"""Canonical V2.1 prompt-assembly path shared by every entry point.

Before this module existed, three call sites assembled prompts independently:
the CLI (`main.py`) ran the raw graph, the Streamlit UI (`ui/app.py`) wired
ContextManager only, and the evaluation runner (`evaluation/runner.py`) built
its own repository-intelligence + planner + context enrichment. The result was
that ``ENABLE_REPOSITORY_INTELLIGENCE`` / ``ENABLE_INCREMENTAL_INDEXING`` were
dead in production and the eval measured a code path users never ran.

`assemble_agent_prompt` is now the one place the V2.1 pipeline stages are
applied. Each stage is gated by its feature flag and is best-effort: a failure
in any stage falls back to the prompt built so far, never raising. With every
flag off (the default) the input prompt is returned unchanged, so existing
behavior is byte-identical.

    raw prompt
      ─► [ENABLE_REPOSITORY_INTELLIGENCE] append key public symbols
      ─► [ENABLE_PLANNER_STACK]          append suggested approach
      ─► [ENABLE_CONTEXT_MANAGER]        assemble final model-ready prompt
"""

from __future__ import annotations

from pathlib import Path

from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


def _apply_repository_intelligence(prompt: str, repo_path: Path, run_id: str) -> str:
    """Append a compact map of each file's public symbols."""
    from agent.repository.manager import RepositoryManager  # noqa: PLC0415

    snapshot = RepositoryManager().parse_repository(repo_path, correlation_id=run_id)
    sym_lines: list[str] = []
    for rf in snapshot.files:
        public_syms = [s.name for s in rf.symbols if s.is_public][:5]
        if public_syms:
            fname = Path(rf.file_path).name
            sym_lines.append(f"  {fname}: {', '.join(public_syms)}")
    if sym_lines:
        return prompt + "\n\nKey symbols:\n" + "\n".join(sym_lines)
    return prompt


def _apply_planner_stack(prompt: str, run_id: str) -> str:
    """Append the planner's numbered task steps and tool hints."""
    from agent.planning.planner_stack import PlannerStack  # noqa: PLC0415

    plan = PlannerStack().plan(prompt, correlation_id=run_id)
    if not plan.tasks:
        return prompt
    steps: list[str] = []
    for i, t in enumerate(plan.tasks, 1):
        line = f"  {i}. {t.description}"
        if t.tool_candidates:
            line += f" [tools: {', '.join(t.tool_candidates[:3])}]"
        steps.append(line)
    return prompt + "\n\nSuggested approach:\n" + "\n".join(steps)


def _apply_context_manager(prompt: str, run_id: str, session_id: str) -> str:
    """Hand the enriched prompt to the ContextManager for final assembly."""
    from agent.context.manager import ContextManager  # noqa: PLC0415

    bundle = ContextManager().build_context(prompt, run_id=run_id, session_id=session_id)
    if bundle.assembled_prompt:
        return bundle.assembled_prompt
    return prompt


def assemble_agent_prompt(
    prompt: str,
    *,
    repo_path: Path | None = None,
    run_id: str = "",
    session_id: str = "",
) -> str:
    """Apply the flag-gated V2.1 pipeline stages to a raw prompt.

    Args:
        prompt: The raw user/task prompt.
        repo_path: Repository root for repository-intelligence enrichment.
            When ``None`` or not a directory, that stage is skipped.
        run_id: Correlation id threaded through emitted pipeline events.
        session_id: Session id passed to the ContextManager.

    Returns:
        The assembled, model-ready prompt. Identical to ``prompt`` when every
        pipeline flag is off.
    """
    enriched = prompt

    if settings.enable_repository_intelligence and repo_path is not None and repo_path.is_dir():
        try:
            enriched = _apply_repository_intelligence(enriched, repo_path, run_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("repository_intelligence_skipped", error=str(exc))

    if settings.enable_planner_stack:
        try:
            enriched = _apply_planner_stack(enriched, run_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("planner_stack_skipped", error=str(exc))

    if settings.enable_context_manager:
        try:
            enriched = _apply_context_manager(enriched, run_id, session_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("context_manager_skipped", error=str(exc))

    return enriched
