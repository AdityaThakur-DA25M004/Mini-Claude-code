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
        state = graph.invoke({"messages": messages, "correction_count": 0})
        messages = state.get("messages", messages)
        last = messages[-1]
        content = last.get("content") if isinstance(last, dict) else getattr(last, "content", str(last))
        console.print(content)


if __name__ == "__main__":
    main()
