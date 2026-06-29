"""Durable storage for runs and checkpoints, behind a Protocol.

The RunManager depends only on :class:`RunStore` — no SQLite calls leak upward.
Two implementations are provided:

  * :class:`InMemoryRunStore` — fast, non-durable, for tests.
  * :class:`SQLiteRunStore` — the default; durable, transactional, thread-safe,
    with a versioned schema for future migrations.

Mirrors the storage conventions in agent/historian/storage.py (raw sqlite3,
JSON-encoded payload columns, ``IF NOT EXISTS`` schema).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Protocol

from agent.run_manager.models import Run, RunCheckpoint

SCHEMA_VERSION = 1


class RunStore(Protocol):
    """Abstract persistence backend for runs and checkpoints."""

    def create_run(self, run: Run) -> None: ...
    def get_run(self, run_id: str) -> Run | None: ...
    def update_run(self, run: Run) -> None: ...
    def list_runs(self, session_id: str | None = None, limit: int = 100) -> list[Run]: ...
    def delete_run(self, run_id: str) -> None: ...

    def save_checkpoint(self, checkpoint: RunCheckpoint) -> None: ...
    def load_checkpoint(self, checkpoint_id: str) -> RunCheckpoint | None: ...
    def latest_checkpoint(self, run_id: str) -> RunCheckpoint | None: ...


class RunNotFoundError(KeyError):
    """Raised when an operation targets a run that does not exist."""


# ── In-memory implementation ────────────────────────────────────────────────


class InMemoryRunStore:
    """Dict-backed store for tests. Deep-copies on read/write so callers cannot
    mutate stored state through a shared reference."""

    def __init__(self) -> None:
        self._runs: dict[str, Run] = {}
        self._checkpoints: dict[str, RunCheckpoint] = {}
        self._lock = threading.Lock()

    def create_run(self, run: Run) -> None:
        with self._lock:
            self._runs[run.run_id] = run.model_copy(deep=True)

    def get_run(self, run_id: str) -> Run | None:
        with self._lock:
            run = self._runs.get(run_id)
            return run.model_copy(deep=True) if run is not None else None

    def update_run(self, run: Run) -> None:
        with self._lock:
            if run.run_id not in self._runs:
                raise RunNotFoundError(run.run_id)
            self._runs[run.run_id] = run.model_copy(deep=True)

    def list_runs(self, session_id: str | None = None, limit: int = 100) -> list[Run]:
        with self._lock:
            runs = [r.model_copy(deep=True) for r in self._runs.values()]
        if session_id is not None:
            runs = [r for r in runs if r.session_id == session_id]
        runs.sort(key=lambda r: r.created_at, reverse=True)
        return runs[:limit]

    def delete_run(self, run_id: str) -> None:
        with self._lock:
            self._runs.pop(run_id, None)
            self._checkpoints = {
                cid: cp for cid, cp in self._checkpoints.items() if cp.run_id != run_id
            }

    def save_checkpoint(self, checkpoint: RunCheckpoint) -> None:
        with self._lock:
            self._checkpoints[checkpoint.checkpoint_id] = checkpoint.model_copy(deep=True)

    def load_checkpoint(self, checkpoint_id: str) -> RunCheckpoint | None:
        with self._lock:
            cp = self._checkpoints.get(checkpoint_id)
            return cp.model_copy(deep=True) if cp is not None else None

    def latest_checkpoint(self, run_id: str) -> RunCheckpoint | None:
        with self._lock:
            candidates = [c for c in self._checkpoints.values() if c.run_id == run_id]
        if not candidates:
            return None
        return max(candidates, key=lambda c: c.created_at).model_copy(deep=True)


# ── SQLite implementation ───────────────────────────────────────────────────

_SCHEMA = """\
CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id     TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    state      TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    snapshot   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_runs_session ON runs(session_id);

CREATE TABLE IF NOT EXISTS checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    run_id        TEXT NOT NULL,
    state         TEXT NOT NULL,
    created_at    REAL NOT NULL,
    snapshot      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_checkpoints_run ON checkpoints(run_id);
"""


class SQLiteRunStore:
    """Durable SQLite-backed store satisfying :class:`RunStore`.

    All writes run inside a transaction (``with conn:``) and are guarded by a
    process-level lock so the connection (opened with ``check_same_thread=False``)
    is safe to share across threads.
    """

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)
            self._conn.execute(
                "INSERT OR IGNORE INTO schema_meta (key, value) VALUES ('version', ?)",
                (str(SCHEMA_VERSION),),
            )

    # -- runs --------------------------------------------------------------

    def create_run(self, run: Run) -> None:
        snapshot = json.dumps(run.model_dump(mode="json"), default=str)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO runs (run_id, session_id, state, created_at, updated_at, snapshot) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (run.run_id, run.session_id, run.state.value, run.created_at, run.updated_at, snapshot),
            )

    def get_run(self, run_id: str) -> Run | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT snapshot FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return Run.model_validate_json(row["snapshot"]) if row is not None else None

    def update_run(self, run: Run) -> None:
        snapshot = json.dumps(run.model_dump(mode="json"), default=str)
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE runs SET state = ?, updated_at = ?, snapshot = ? WHERE run_id = ?",
                (run.state.value, run.updated_at, snapshot, run.run_id),
            )
            if cur.rowcount == 0:
                raise RunNotFoundError(run.run_id)

    def list_runs(self, session_id: str | None = None, limit: int = 100) -> list[Run]:
        with self._lock:
            if session_id is not None:
                rows = self._conn.execute(
                    "SELECT snapshot FROM runs WHERE session_id = ? "
                    "ORDER BY created_at DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT snapshot FROM runs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [Run.model_validate_json(row["snapshot"]) for row in rows]

    def delete_run(self, run_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM checkpoints WHERE run_id = ?", (run_id,))
            self._conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))

    # -- checkpoints -------------------------------------------------------

    def save_checkpoint(self, checkpoint: RunCheckpoint) -> None:
        snapshot = json.dumps(checkpoint.model_dump(mode="json"), default=str)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO checkpoints (checkpoint_id, run_id, state, created_at, snapshot) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    checkpoint.checkpoint_id,
                    checkpoint.run_id,
                    checkpoint.state.value,
                    checkpoint.created_at,
                    snapshot,
                ),
            )

    def load_checkpoint(self, checkpoint_id: str) -> RunCheckpoint | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT snapshot FROM checkpoints WHERE checkpoint_id = ?", (checkpoint_id,)
            ).fetchone()
        return RunCheckpoint.model_validate_json(row["snapshot"]) if row is not None else None

    def latest_checkpoint(self, run_id: str) -> RunCheckpoint | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT snapshot FROM checkpoints WHERE run_id = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (run_id,),
            ).fetchone()
        return RunCheckpoint.model_validate_json(row["snapshot"]) if row is not None else None

    def close(self) -> None:
        with self._lock:
            self._conn.close()


__all__ = [
    "RunStore",
    "InMemoryRunStore",
    "SQLiteRunStore",
    "RunNotFoundError",
    "SCHEMA_VERSION",
]
