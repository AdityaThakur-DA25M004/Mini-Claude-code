"""Tests for FingerprintEngine: SHA-256 correctness, mtime-only exemption."""

from __future__ import annotations

import hashlib
import time

import pytest

from agent.repository.index.exceptions import FingerprintError
from agent.repository.index.fingerprint import FingerprintEngine
from agent.repository.index.models import FileFingerprint


class TestFingerprintFile:
    def test_returns_fingerprint(self, tmp_path) -> None:
        f = tmp_path / "a.py"
        f.write_text("x = 1")
        fp = FingerprintEngine().fingerprint_file(f, tmp_path)
        assert isinstance(fp, FileFingerprint)

    def test_content_hash_is_sha256(self, tmp_path) -> None:
        content = b"print('hello')"
        f = tmp_path / "a.py"
        f.write_bytes(content)
        fp = FingerprintEngine().fingerprint_file(f, tmp_path)
        expected = hashlib.sha256(content).hexdigest()
        assert fp.content_hash == expected

    def test_path_is_relative_posix(self, tmp_path) -> None:
        (tmp_path / "sub").mkdir()
        f = tmp_path / "sub" / "a.py"
        f.write_text("")
        fp = FingerprintEngine().fingerprint_file(f, tmp_path)
        assert fp.file_path == "sub/a.py"

    def test_size_bytes_correct(self, tmp_path) -> None:
        content = b"x" * 100
        f = tmp_path / "a.py"
        f.write_bytes(content)
        fp = FingerprintEngine().fingerprint_file(f, tmp_path)
        assert fp.size_bytes == 100

    def test_missing_file_raises(self, tmp_path) -> None:
        with pytest.raises(FingerprintError):
            FingerprintEngine().fingerprint_file(tmp_path / "missing.py", tmp_path)

    def test_schema_version(self, tmp_path) -> None:
        f = tmp_path / "a.py"
        f.write_text("")
        fp = FingerprintEngine().fingerprint_file(f, tmp_path)
        assert fp.schema_version == 1

    def test_language_python(self, tmp_path) -> None:
        f = tmp_path / "a.py"
        f.write_text("")
        fp = FingerprintEngine().fingerprint_file(f, tmp_path)
        assert fp.language == "python"


class TestContentChanged:
    def _fp(self, content: bytes, mtime: float = 1.0, size: int = 0) -> FileFingerprint:
        digest = hashlib.sha256(content).hexdigest()
        return FileFingerprint(
            file_path="a.py",
            content_hash=digest,
            mtime=mtime,
            size_bytes=size or len(content),
        )

    def test_same_content_same_mtime_not_changed(self) -> None:
        fp = self._fp(b"x=1", mtime=1.0)
        assert FingerprintEngine().content_changed(fp, fp) is False

    def test_different_content_is_changed(self) -> None:
        # Use different mtime so the fast-path (mtime+size check) does not hide
        # the hash difference — reflects real usage where content change → mtime change.
        old = self._fp(b"x=1", mtime=1.0)
        new = self._fp(b"x=2", mtime=2.0)
        assert FingerprintEngine().content_changed(old, new) is True

    def test_same_hash_different_mtime_not_changed(self) -> None:
        content = b"x=1"
        old = self._fp(content, mtime=1.0)
        new = self._fp(content, mtime=2.0)
        assert FingerprintEngine().content_changed(old, new) is False

    def test_mtime_and_size_same_skip_hash_comparison(self) -> None:
        content = b"x=1"
        old = self._fp(content, mtime=5.0, size=3)
        # Build a new fp with same mtime+size but corrupt hash to prove we skip comparison
        import pydantic
        new = FileFingerprint(
            file_path="a.py",
            content_hash="deadbeef" * 8,  # wrong hash
            mtime=5.0,
            size_bytes=3,
        )
        # Fast path: mtime+size equal → not changed regardless of hash
        assert FingerprintEngine().content_changed(old, new) is False


class TestScanDirectory:
    def test_returns_dict(self, tmp_path) -> None:
        (tmp_path / "a.py").write_text("x=1")
        result = FingerprintEngine().scan_directory(tmp_path)
        assert isinstance(result, dict)

    def test_keys_are_posix_paths(self, tmp_path) -> None:
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "mod.py").write_text("")
        result = FingerprintEngine().scan_directory(tmp_path)
        assert "sub/mod.py" in result

    def test_excludes_venv(self, tmp_path) -> None:
        (tmp_path / ".venv").mkdir()
        (tmp_path / ".venv" / "site.py").write_text("")
        (tmp_path / "keep.py").write_text("")
        result = FingerprintEngine().scan_directory(tmp_path)
        assert all(".venv" not in k for k in result)

    def test_exclude_tests_flag(self, tmp_path) -> None:
        (tmp_path / "test_foo.py").write_text("")
        (tmp_path / "main.py").write_text("")
        result = FingerprintEngine().scan_directory(tmp_path, exclude_dirs=frozenset(), include_tests=False)
        assert "main.py" in result
        assert "test_foo.py" not in result

    def test_values_are_fingerprints(self, tmp_path) -> None:
        (tmp_path / "x.py").write_text("y=2")
        result = FingerprintEngine().scan_directory(tmp_path)
        assert all(isinstance(v, FileFingerprint) for v in result.values())
