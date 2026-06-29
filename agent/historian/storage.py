"""SQLite storage backend for the Historian.

Implements the HistorianStorage protocol from service.py. The schema stores
raw events and summaries. No SQLite-specific assumptions leak into the
Historian or MCP layers (per docs/mcp_architecture.md).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from agent.historian.events import Event, EventType


_SCHEMA = """\
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp  REAL    NOT NULL,
    session_id TEXT    NOT NULL,
    tool_name  TEXT    NOT NULL,
    event_type TEXT    NOT NULL,
    metadata   TEXT    NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
CREATE INDEX IF NOT EXISTS idx_events_type    ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_events_tool    ON events(tool_name);

CREATE TABLE IF NOT EXISTS summaries (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT    NOT NULL,
    created_at REAL    NOT NULL,
    content    TEXT    NOT NULL,
    event_count INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_summaries_session ON summaries(session_id);
"""


class SQLiteStorage:
    """SQLite-backed storage satisfying the HistorianStorage protocol."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)

    def store_event(self, event: Event) -> None:
        self._conn.execute(
            "INSERT INTO events (timestamp, session_id, tool_name, event_type, metadata) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                event.timestamp,
                event.session_id,
                event.tool_name,
                event.event_type.value,
                json.dumps(event.metadata, default=str),
            ),
        )
        self._conn.commit()

    def get_events(
        self,
        session_id: str | None = None,
        event_type: str | None = None,
        tool_name: str | None = None,
        limit: int = 100,
    ) -> list[Event]:
        clauses: list[str] = []
        params: list[Any] = []
        if session_id is not None:
            clauses.append("session_id = ?")
            params.append(session_id)
        if event_type is not None:
            clauses.append("event_type = ?")
            params.append(event_type)
        if tool_name is not None:
            clauses.append("tool_name = ?")
            params.append(tool_name)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = (
            f"SELECT timestamp, session_id, tool_name, event_type, metadata "
            f"FROM events {where} ORDER BY id ASC"
        )

        # Apply limit: return the last `limit` events (most recent)
        rows = self._conn.execute(query, params).fetchall()
        rows = rows[-limit:]

        return [
            Event(
                timestamp=row["timestamp"],
                session_id=row["session_id"],
                tool_name=row["tool_name"],
                event_type=EventType(row["event_type"]),
                metadata=json.loads(row["metadata"]),
            )
            for row in rows
        ]

    # ── Summary storage ──────────────────────────────────────────────────────

    def store_summary(
        self, session_id: str, content: str, created_at: float, event_count: int
    ) -> None:
        self._conn.execute(
            "INSERT INTO summaries (session_id, created_at, content, event_count) "
            "VALUES (?, ?, ?, ?)",
            (session_id, created_at, content, event_count),
        )
        self._conn.commit()

    def get_summaries(
        self, session_id: str | None = None, limit: int = 10
    ) -> list[dict[str, Any]]:
        if session_id is not None:
            rows = self._conn.execute(
                "SELECT session_id, created_at, content, event_count "
                "FROM summaries WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT session_id, created_at, content, event_count "
                "FROM summaries ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        self._conn.close()
