"""Process-wide Historian singleton.

Provides a configured Historian wired to the global EventBus. Both the
MCP server and the Streamlit UI import from here to get the same instance.
"""

from __future__ import annotations

from pathlib import Path

from agent.historian.bus import get_event_bus
from agent.historian.service import Historian
from agent.historian.storage import SQLiteStorage

_historian: Historian | None = None

_DEFAULT_DB = Path(__file__).resolve().parent.parent.parent / ".cache" / "historian.db"


def get_historian(db_path: str | Path | None = None) -> Historian:
    """Return the process-wide Historian, creating it on first call."""
    global _historian
    if _historian is None:
        path = Path(db_path) if db_path else _DEFAULT_DB
        path.parent.mkdir(parents=True, exist_ok=True)
        storage = SQLiteStorage(path)
        _historian = Historian(storage=storage, summary_interval=10)
        _historian.subscribe(get_event_bus())
    return _historian


def reset_historian() -> None:
    """Replace the global Historian (for tests)."""
    global _historian
    _historian = None
