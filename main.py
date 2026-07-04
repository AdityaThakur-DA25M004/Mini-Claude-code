"""CLI entry point for Mini Claude Code."""

from __future__ import annotations

try:
    from rich.console import Console
except Exception:
    class Console:  # type: ignore[no-redef]  # offline fallback when rich is absent
        def print(self, *values: object, **_: object) -> None:
            print(*values)

        def input(self, prompt: str = "") -> str:
            return input(prompt)

from pathlib import Path

from agent.graph import graph
from agent.prompt_pipeline import assemble_agent_prompt
from config import settings
from utils.logger import get_logger

console = Console()
logger = get_logger(__name__)


def main() -> None:
    """Run an interactive terminal chat."""

    logger.info("cli_started")
    messages: list[dict[str, str]] = []
    console.print("[bold]Mini Claude Code[/bold] - type 'exit' to quit")
    while True:
        text = console.input("> ").strip()
        if text.lower() in {"exit", "quit"}:
            break
        # Apply the shared V2.1 pipeline (repository intelligence, planner,
        # context manager) to the user's turn. With every flag off this returns
        # `text` unchanged, so default CLI behavior is identical.
        enriched = assemble_agent_prompt(text, repo_path=Path.cwd())
        messages.append({"role": "user", "content": enriched})

        def _invoke(_messages: list[dict[str, str]] = messages) -> dict:
            return graph.invoke({"messages": _messages, "correction_count": 0})

        # Flag off: call the graph directly (unchanged). Flag on: bracket the
        # same call with the Run Manager lifecycle (UI -> RunManager -> graph).
        if settings.enable_run_manager:
            from agent.run_manager import get_run_manager

            state = get_run_manager().execute("chat: " + text, executor=_invoke)
        else:
            state = _invoke()
        messages = state.get("messages", messages)
        last = messages[-1]
        content = last.get("content") if isinstance(last, dict) else getattr(last, "content", str(last))
        console.print(content)


if __name__ == "__main__":
    main()
