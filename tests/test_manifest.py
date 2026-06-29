"""Tests for RepositoryManifest: diff, update, apply_changeset, rename detection."""

from __future__ import annotations

import hashlib

from agent.repository.index.manifest import RepositoryManifest
from agent.repository.index.models import ChangeKind, FileFingerprint


def _fp(path: str, content: bytes = b"x", mtime: float = 1.0) -> FileFingerprint:
    digest = hashlib.sha256(content).hexdigest()
    return FileFingerprint(
        file_path=path,
        content_hash=digest,
        mtime=mtime,
        size_bytes=len(content),
    )


class TestDiff:
    def test_empty_manifest_all_added(self) -> None:
        m = RepositoryManifest()
        fps = {"a.py": _fp("a.py"), "b.py": _fp("b.py")}
        cs = m.diff(fps)
        assert cs.total_added == 2
        assert cs.total_modified == 0
        assert cs.total_deleted == 0

    def test_unchanged_file_reported_unchanged(self) -> None:
        fp = _fp("a.py", b"x", mtime=1.0)
        m = RepositoryManifest()
        m.update({"a.py": fp})
        cs = m.diff({"a.py": fp})
        assert cs.total_unchanged == 1
        assert cs.total_modified == 0

    def test_modified_file_detected(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py", b"old", mtime=1.0)})
        cs = m.diff({"a.py": _fp("a.py", b"new", mtime=2.0)})
        assert cs.total_modified == 1
        kinds = {c.kind for c in cs.changes}
        assert ChangeKind.Modified in kinds

    def test_deleted_file_detected(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py"), "b.py": _fp("b.py")})
        cs = m.diff({"a.py": _fp("a.py")})
        assert cs.total_deleted == 1

    def test_rename_detection(self) -> None:
        content = b"same content"
        m = RepositoryManifest()
        m.update({"old.py": _fp("old.py", content)})
        cs = m.diff({"new.py": _fp("new.py", content)})
        assert cs.total_renamed == 1
        assert cs.total_deleted == 0
        assert cs.total_added == 0

    def test_has_changes_false_when_unchanged(self) -> None:
        fp = _fp("a.py")
        m = RepositoryManifest()
        m.update({"a.py": fp})
        cs = m.diff({"a.py": fp})
        assert not cs.has_changes

    def test_affected_paths_excludes_deleted(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py")})
        cs = m.diff({})
        assert "a.py" not in cs.affected_paths
        assert "a.py" in cs.deleted_paths

    def test_changeset_root_path_stored(self) -> None:
        m = RepositoryManifest()
        cs = m.diff({}, root_path="/myrepo")
        assert cs.root_path == "/myrepo"


class TestUpdate:
    def test_update_sets_file_count(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py"), "b.py": _fp("b.py")})
        assert m.file_count == 2

    def test_update_prunes_deleted(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py"), "b.py": _fp("b.py")})
        m.update({"a.py": _fp("a.py")})
        assert "b.py" not in m.indexed_files

    def test_last_scan_set_after_update(self) -> None:
        import time
        m = RepositoryManifest()
        before = time.time()
        m.update({"a.py": _fp("a.py")})
        after = time.time()
        assert before <= m.last_scan <= after

    def test_get_returns_fingerprint(self) -> None:
        fp = _fp("a.py")
        m = RepositoryManifest()
        m.update({"a.py": fp})
        assert m.get("a.py") == fp

    def test_get_unknown_returns_none(self) -> None:
        m = RepositoryManifest()
        assert m.get("missing.py") is None


class TestApplyChangeset:
    def test_incremental_update_adds_new_file(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py")})
        new_fps = {"a.py": _fp("a.py"), "b.py": _fp("b.py")}
        cs = m.diff(new_fps)
        m.apply_changeset(cs, new_fps)
        assert m.file_count == 2

    def test_incremental_update_removes_deleted(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py"), "b.py": _fp("b.py")})
        new_fps = {"a.py": _fp("a.py")}
        cs = m.diff(new_fps)
        m.apply_changeset(cs, new_fps)
        assert "b.py" not in m.indexed_files


class TestClear:
    def test_clear_resets_file_count(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py")})
        m.clear()
        assert m.file_count == 0

    def test_clear_resets_last_scan(self) -> None:
        m = RepositoryManifest()
        m.update({"a.py": _fp("a.py")})
        m.clear()
        assert m.last_scan == 0.0
