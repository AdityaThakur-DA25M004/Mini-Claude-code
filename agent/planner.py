"""Planning helpers for multi-file generation."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(slots=True)
class PlannedFile:
    """One file in a generated package plan."""

    path: str
    purpose: str
    content: str


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return slug[:40] or "generated_package"


def plan_package(spec: str, package_name: str | None = None) -> list[PlannedFile]:
    """Create a conservative 3-file Python package plan from a natural-language spec."""

    name = package_name or _slug(spec)
    module = name.replace("-", "_")
    title = spec.strip().rstrip(".")
    return [
        PlannedFile(
            path=f"{module}/__init__.py",
            purpose="Expose the package public API.",
            content=f'"""Generated package for: {title}."""\n\nfrom .core import run\n\n__all__ = ["run"]\n',
        ),
        PlannedFile(
            path=f"{module}/core.py",
            purpose="Implement the main behavior.",
            content=(
                "from __future__ import annotations\n\n\n"
                "def run(*args: object, **kwargs: object) -> dict[str, object]:\n"
                f'    """Execute the package workflow for: {title}."""\n'
                "    return {\"status\": \"planned\", \"args\": list(args), \"kwargs\": kwargs}\n"
            ),
        ),
        PlannedFile(
            path=f"tests/test_{module}.py",
            purpose="Verify the generated package entry point.",
            content=(
                f"from {module} import run\n\n\n"
                "def test_run_returns_status() -> None:\n"
                "    result = run()\n"
                "    assert result[\"status\"] == \"planned\"\n"
            ),
        ),
    ]


def render_package_plan(spec: str, package_name: str | None = None) -> str:
    """Render a package plan as a readable multi-file artifact."""

    files = plan_package(spec, package_name)
    sections = []
    for item in files:
        sections.append(f"# FILE: {item.path}\n# PURPOSE: {item.purpose}\n{item.content}")
    return "\n\n".join(sections)
