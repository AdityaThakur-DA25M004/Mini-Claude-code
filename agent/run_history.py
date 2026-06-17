"""Persistent run history — every agent run recorded in SQLite.

Tracks prompt, model, tools used, cost, latency, and test result so the
Streamlit "Runs" tab can show a dashboard of activity over time.
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(slots=True)
class RunRecord:
    """One recorded agent run."""

    run_id: str
    kind: str                       # "chat" | "review" | "eval" | "patch" | "pr_review"
    prompt: str
    model: str
    tools_used: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    latency_s: float = 0.0
    test_passed: bool | None = None
    prompt_version: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RunHistory:
    """SQLite-backed store of agent runs."""

    def __init__(self, path: str | Path = ".cache/runs.sqlite") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id         TEXT PRIMARY KEY,
                    kind           TEXT,
                    prompt         TEXT,
                    model          TEXT,
                    tools_used     TEXT,
                    cost_usd       REAL,
                    latency_s      REAL,
                    test_passed    INTEGER,
                    prompt_version TEXT,
                    metadata       TEXT,
                    created_at     REAL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_runs_kind ON runs(kind)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at)")

    def record(
        self,
        kind: str,
        prompt: str,
        model: str,
        tools_used: list[str] | None = None,
        cost_usd: float = 0.0,
        latency_s: float = 0.0,
        test_passed: bool | None = None,
        prompt_version: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> RunRecord:
        """Persist a run and return the created record."""
        record = RunRecord(
            run_id=uuid.uuid4().hex[:12],
            kind=kind,
            prompt=prompt[:2000],
            model=model,
            tools_used=tools_used or [],
            cost_usd=round(cost_usd, 6),
            latency_s=round(latency_s, 3),
            test_passed=test_passed,
            prompt_version=prompt_version,
            metadata=metadata or {},
        )
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    record.run_id, record.kind, record.prompt, record.model,
                    json.dumps(record.tools_used), record.cost_usd, record.latency_s,
                    None if record.test_passed is None else int(record.test_passed),
                    record.prompt_version, json.dumps(record.metadata), record.created_at,
                ),
            )
        logger.info("run_recorded", run_id=record.run_id, kind=kind, cost=record.cost_usd)
        return record

    def list_runs(self, kind: str | None = None, limit: int = 100) -> list[RunRecord]:
        """Return recent runs, newest first, optionally filtered by kind."""
        query = "SELECT * FROM runs"
        params: tuple = ()
        if kind:
            query += " WHERE kind=?"
            params = (kind,)
        query += " ORDER BY created_at DESC LIMIT ?"
        params = (*params, limit)

        with sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_record(row) for row in rows]

    def stats(self) -> dict[str, Any]:
        """Aggregate dashboard stats across all runs."""
        with sqlite3.connect(self.path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            total_cost = conn.execute("SELECT COALESCE(SUM(cost_usd),0) FROM runs").fetchone()[0]
            avg_latency = conn.execute("SELECT COALESCE(AVG(latency_s),0) FROM runs").fetchone()[0]
            pass_count = conn.execute(
                "SELECT COUNT(*) FROM runs WHERE test_passed=1"
            ).fetchone()[0]
            tested = conn.execute(
                "SELECT COUNT(*) FROM runs WHERE test_passed IS NOT NULL"
            ).fetchone()[0]
            by_kind = dict(
                conn.execute("SELECT kind, COUNT(*) FROM runs GROUP BY kind").fetchall()
            )
            by_model = dict(
                conn.execute("SELECT model, COUNT(*) FROM runs GROUP BY model").fetchall()
            )
        return {
            "total_runs": total,
            "total_cost_usd": round(total_cost, 4),
            "avg_latency_s": round(avg_latency, 3),
            "pass_rate": round(pass_count / tested, 3) if tested else None,
            "by_kind": by_kind,
            "by_model": by_model,
        }

    def _row_to_record(self, row: sqlite3.Row) -> RunRecord:
        return RunRecord(
            run_id=row["run_id"],
            kind=row["kind"],
            prompt=row["prompt"],
            model=row["model"],
            tools_used=json.loads(row["tools_used"]) if row["tools_used"] else [],
            cost_usd=row["cost_usd"],
            latency_s=row["latency_s"],
            test_passed=None if row["test_passed"] is None else bool(row["test_passed"]),
            prompt_version=row["prompt_version"] or "",
            metadata=json.loads(row["metadata"]) if row["metadata"] else {},
            created_at=row["created_at"],
        )
