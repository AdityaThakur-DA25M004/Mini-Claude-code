"""Message parsing helpers extracted verbatim from the original ``ui/app.py``.

These decode LangGraph message objects/dicts into user-facing text and roles.
Behavior is unchanged from the monolithic app — only the module location and the
public (non-underscore) names differ.
"""

from __future__ import annotations

from typing import Any

ROLE_MAP = {"human": "user", "ai": "assistant", "user": "user", "assistant": "assistant"}


def content(msg: Any) -> str:
    """Extract ONLY user-facing text; drop tool_use / tool_result / thinking blocks."""
    if isinstance(msg, dict):
        c = msg.get("content", "")
    else:
        c = getattr(msg, "content", msg)

    if isinstance(c, list):
        texts: list[str] = []
        for block in c:
            if isinstance(block, dict):
                if block.get("type") == "text" and block.get("text"):
                    texts.append(block["text"])
            elif isinstance(block, str):
                texts.append(block)
            else:
                btype = getattr(block, "type", None)
                btext = getattr(block, "text", None)
                if (btype == "text" or btype is None) and btext:
                    texts.append(btext)
        return "\n".join(t for t in texts if t).strip()

    return str(c).strip() if c is not None else ""


def is_assistant_text(msg: Any) -> bool:
    """True if a message is a final assistant text turn (not a tool message)."""
    if isinstance(msg, dict):
        role = msg.get("role", "")
        if role == "tool":
            return False
        return role in ("assistant", "ai")
    mtype = getattr(msg, "type", "")
    if mtype == "tool":
        return False
    if mtype in ("ai", "assistant"):
        return bool(content(msg))
    return False


def normalize_role(m: Any) -> str:
    """Map a raw message role/type onto a Streamlit chat role."""
    if isinstance(m, dict):
        return ROLE_MAP.get(m.get("role", "assistant"), "assistant")
    return ROLE_MAP.get(getattr(m, "type", "assistant"), "assistant")
