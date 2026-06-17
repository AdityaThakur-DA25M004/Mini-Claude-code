"""Lightweight episodic and semantic memory."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class MemoryStore:
    """SQLite-backed conversation and profile memory."""

    path: Path = Path(".cache/memory.sqlite")

    def __post_init__(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS episodes "
                "(id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS facts "
                "(key TEXT PRIMARY KEY, value TEXT, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP)"
            )

    def append_message(self, session_id: str, role: str, content: str) -> None:
        """Persist one conversation message."""

        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "INSERT INTO episodes(session_id, role, content) VALUES (?, ?, ?)",
                (session_id, role, content),
            )

    def load_messages(self, session_id: str, limit: int = 50) -> list[dict[str, str]]:
        """Load recent messages for a session."""

        with sqlite3.connect(self.path) as conn:
            rows = conn.execute(
                "SELECT role, content FROM episodes WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [{"role": role, "content": content} for role, content in reversed(rows)]

    def set_fact(self, key: str, value: Any) -> None:
        """Persist a semantic user/project fact."""

        payload = json.dumps(value)
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "INSERT INTO facts(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
                (key, payload),
            )

    def get_fact(self, key: str, default: Any = None) -> Any:
        """Read a semantic fact."""

        with sqlite3.connect(self.path) as conn:
            row = conn.execute("SELECT value FROM facts WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default
