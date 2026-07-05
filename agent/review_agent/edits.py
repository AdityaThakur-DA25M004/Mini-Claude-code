"""Capture generated edits from the loop's message history.

Edits reach the repository through two tools — ``edit_file(file_path, content)``
and ``write_and_test(workspace_root, file_path, content, ...)`` — so the set of
generated edits for a turn is exactly the ``(file_path, content)`` pairs in those
tool calls, with test outcomes attached from the matching ``write_and_test``
result. Deterministic; mirrors the message-shape helpers in :mod:`agent.loop`.
"""

from __future__ import annotations

import json
from typing import Any

from agent.repository.advisor_util import is_test_file
from agent.review_agent.models import EditRecord

_EDIT_TOOLS = {"edit_file", "write_and_test"}


def _role(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("role") or message.get("type") or "")
    return str(getattr(message, "type", "") or getattr(message, "role", ""))


def _tool_calls(message: Any) -> list[dict[str, Any]]:
    if isinstance(message, dict):
        return list(message.get("tool_calls") or [])
    return list(getattr(message, "tool_calls", None) or [])


def _call_field(call: Any, key: str, default: Any = None) -> Any:
    if isinstance(call, dict):
        return call.get(key, default)
    return getattr(call, key, default)


def _tool_result_by_id(messages: list[Any]) -> dict[str, str]:
    """Map tool_call_id → tool-message content (for write_and_test outcomes)."""
    out: dict[str, str] = {}
    for m in messages:
        if _role(m) != "tool":
            continue
        cid = m.get("tool_call_id", "") if isinstance(m, dict) else getattr(m, "tool_call_id", "")
        content = m.get("content", "") if isinstance(m, dict) else getattr(m, "content", "")
        if cid:
            out[str(cid)] = str(content)
    return out


def extract_edits(messages: list[Any]) -> list[EditRecord]:
    """Return the generated edits for this turn, latest content per file.

    When a file is edited multiple times only the final edit is kept (that is
    what will be committed), but a failing/rolled-back outcome on any edit of the
    file is preserved so verification can flag it.
    """
    results = _tool_result_by_id(messages)
    by_file: dict[str, EditRecord] = {}

    for m in messages:
        if _role(m) not in ("ai", "assistant"):
            continue
        for call in _tool_calls(m):
            name = str(_call_field(call, "name", "") or "")
            if name not in _EDIT_TOOLS:
                continue
            args = _call_field(call, "args", {}) or {}
            file_path = str(args.get("file_path", "") or "")
            content = str(args.get("content", "") or "")
            if not file_path:
                continue

            tests_passed: bool | None = None
            rolled_back = False
            if name == "write_and_test":
                raw = results.get(str(_call_field(call, "id", "") or ""), "")
                try:
                    data = json.loads(raw)
                    tests_passed = data.get("passed")
                    rolled_back = bool(data.get("rolled_back", False))
                except (json.JSONDecodeError, ValueError, TypeError):
                    pass

            prior = by_file.get(file_path)
            by_file[file_path] = EditRecord(
                file_path=file_path,
                content=content,
                tool=name,
                is_test=is_test_file(file_path),
                tests_passed=tests_passed,
                # once rolled back for a file, remember it
                rolled_back=rolled_back or bool(prior and prior.rolled_back),
            )

    return list(by_file.values())
