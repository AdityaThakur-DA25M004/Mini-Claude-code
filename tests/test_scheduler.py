"""Tests for IncrementalScheduler: batching, coalescing, prioritisation."""

from __future__ import annotations

import pytest

from agent.repository.index.exceptions import SchedulerError
from agent.repository.index.models import ChangeKind, ChangeSet, FileChange
from agent.repository.index.scheduler import IncrementalScheduler


def _cs(*paths: str, kind: ChangeKind = ChangeKind.Modified) -> ChangeSet:
    changes = tuple(FileChange(file_path=p, kind=kind, new_hash="abc") for p in paths)
    added    = sum(1 for c in changes if c.kind is ChangeKind.Added)
    modified = sum(1 for c in changes if c.kind is ChangeKind.Modified)
    return ChangeSet(
        root_path="/r",
        changes=changes,
        total_added=added,
        total_modified=modified,
    )


class TestSchedule:
    def test_returns_list(self) -> None:
        s = IncrementalScheduler()
        cs = _cs("a.py")
        assert isinstance(s.schedule(cs), list)

    def test_modified_file_in_work_list(self) -> None:
        s = IncrementalScheduler()
        result = s.schedule(_cs("a.py"))
        assert "a.py" in result

    def test_deleted_not_in_work_list(self) -> None:
        s = IncrementalScheduler()
        cs = _cs("gone.py", kind=ChangeKind.Deleted)
        assert "gone.py" not in s.schedule(cs)

    def test_unchanged_not_in_work_list(self) -> None:
        s = IncrementalScheduler()
        cs = _cs("same.py", kind=ChangeKind.Unchanged)
        assert "same.py" not in s.schedule(cs)

    def test_active_files_prioritised(self) -> None:
        s = IncrementalScheduler()
        cs = _cs("a.py", "b.py", "c.py")
        result = s.schedule(cs, active_files=["c.py"])
        assert result[0] == "c.py"

    def test_remainder_sorted_alphabetically(self) -> None:
        s = IncrementalScheduler()
        cs = _cs("b.py", "a.py", "c.py")
        result = s.schedule(cs, active_files=["b.py"])
        assert result[0] == "b.py"
        assert result[1:] == ["a.py", "c.py"]

    def test_batch_size_limits_output(self) -> None:
        s = IncrementalScheduler(batch_size=2)
        cs = _cs("a.py", "b.py", "c.py")
        assert len(s.schedule(cs)) == 2

    def test_batch_size_zero_no_limit(self) -> None:
        s = IncrementalScheduler(batch_size=0)
        cs = _cs("a.py", "b.py", "c.py")
        assert len(s.schedule(cs)) == 3

    def test_negative_batch_size_raises(self) -> None:
        with pytest.raises(SchedulerError):
            IncrementalScheduler(batch_size=-1)

    def test_empty_changeset_returns_empty(self) -> None:
        s = IncrementalScheduler()
        cs = ChangeSet(root_path="/r")
        assert s.schedule(cs) == []


class TestCoalesce:
    def test_removes_duplicates(self) -> None:
        s = IncrementalScheduler()
        result = s.coalesce(["a.py", "b.py", "a.py"])
        assert result == ["a.py", "b.py"]

    def test_preserves_order(self) -> None:
        s = IncrementalScheduler()
        result = s.coalesce(["c.py", "a.py", "b.py"])
        assert result == ["c.py", "a.py", "b.py"]

    def test_empty_list(self) -> None:
        assert IncrementalScheduler().coalesce([]) == []
