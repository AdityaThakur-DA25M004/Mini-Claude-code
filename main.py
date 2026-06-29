"""CLI entry point for Mini Claude Code."""

from __future__ import annotations

try:
    from rich.console import Console
except Exception:
    class Console:
        def print(self, *values: object, **_: object) -> None:
            print(*values)

        def input(self, prompt: str = "") -> str:
            return input(prompt)

from agent.graph import graph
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
        messages.append({"role": "user", "content": text})

        def _invoke() -> dict:
            return graph.invoke({"messages": messages, "correction_count": 0})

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
