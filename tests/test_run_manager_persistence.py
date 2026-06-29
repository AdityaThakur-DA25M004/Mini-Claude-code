"""Tests for Run Manager persistence backends (InMemory + SQLite)."""

from __future__ import annotations

import pytest

from agent.run_manager.checkpoint import make_checkpoint
from agent.run_manager.models import Run, RunState
from agent.run_manager.persistence import (
    InMemoryRunStore,
    RunNotFoundError,
    SQLiteRunStore,
)


@pytest.fixture(params=["memory", "sqlite"])
def store(request, tmp_path):
    if request.param == "memory":
        yield InMemoryRunStore()
    else:
        s = SQLiteRunStore(tmp_path / "runs.db")
        yield s
        s.close()


class TestRunStoreContract:
    def test_create_and_get(self, store) -> None:
        run = Run(session_id="s1", goal="g")
        store.create_run(run)
        loaded = store.get_run(run.run_id)
        assert loaded == run

    def test_get_missing_returns_none(self, store) -> None:
        assert store.get_run("nope") is None

    def test_update_run(self, store) -> None:
        run = Run(session_id="s1")
        store.create_run(run)
        moved = run.with_state(RunState.Planning)
        store.update_run(moved)
        assert store.get_run(run.run_id).state is RunState.Planning

    def test_update_missing_raises(self, store) -> None:
        with pytest.raises(RunNotFoundError):
            store.update_run(Run(session_id="s1"))

    def test_immutability_no_shared_reference(self, store) -> None:
        run = Run(session_id="s1", metadata={"k": "v"})
        store.create_run(run)
        loaded = store.get_run(run.run_id)
        loaded.metadata["k"] = "mutated"
        # The stored copy must be unaffected.
        assert store.get_run(run.run_id).metadata == {"k": "v"}

    def test_list_runs_filtered_by_session(self, store) -> None:
        store.create_run(Run(session_id="s1"))
        store.create_run(Run(session_id="s1"))
        store.create_run(Run(session_id="s2"))
        assert len(store.list_runs(session_id="s1")) == 2
        assert len(store.list_runs()) == 3

    def test_delete_run_removes_checkpoints(self, store) -> None:
        run = Run(session_id="s1")
        store.create_run(run)
        store.save_checkpoint(make_checkpoint(run))
        store.delete_run(run.run_id)
        assert store.get_run(run.run_id) is None
        assert store.latest_checkpoint(run.run_id) is None


class TestCheckpoints:
    def test_save_load_roundtrip(self, store) -> None:
        run = Run(session_id="s1").with_state(RunState.Planning)
        cp = make_checkpoint(run, {"messages": [1, 2, 3]})
        store.save_checkpoint(cp)
        assert store.load_checkpoint(cp.checkpoint_id) == cp

    def test_latest_checkpoint(self, store) -> None:
        run = Run(session_id="s1")
        store.create_run(run)
        first = make_checkpoint(run.with_state(RunState.Planning))
        store.save_checkpoint(first)
        second = make_checkpoint(run.with_state(RunState.Planning).with_state(RunState.Editing))
        # Force a strictly later timestamp on the second checkpoint.
        second = second.model_copy(update={"created_at": first.created_at + 1.0})
        store.save_checkpoint(second)
        assert store.latest_checkpoint(run.run_id).checkpoint_id == second.checkpoint_id


class TestSQLiteDurability:
    def test_restart_recovery(self, tmp_path) -> None:
        db = tmp_path / "runs.db"
        store = SQLiteRunStore(db)
        run = Run(session_id="s1", goal="persist me").with_state(RunState.Planning)
        store.create_run(run)
        store.save_checkpoint(make_checkpoint(run, {"messages": ["x"]}))
        store.close()

        # Fresh process: re-open the same file.
        reopened = SQLiteRunStore(db)
        loaded = reopened.get_run(run.run_id)
        assert loaded is not None
        assert loaded.goal == "persist me"
        assert reopened.latest_checkpoint(run.run_id) is not None
        reopened.close()

    def test_schema_version_recorded(self, tmp_path) -> None:
        store = SQLiteRunStore(tmp_path / "runs.db")
        row = store._conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'version'"
        ).fetchone()
        assert row["value"] == "1"
        store.close()
