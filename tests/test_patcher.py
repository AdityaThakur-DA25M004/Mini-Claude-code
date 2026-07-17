"""Security-boundary tests for the Workspace patcher.

These focus on the *escape* vectors — symlinks, nested protected directories,
and secret filenames — that guard the agent against reading/writing outside its
sandbox or clobbering credentials. Basic propose/apply/rollback behavior is
covered in ``test_features.py``; this file deliberately targets the paths an
attacker (or a confused model) would take to break out.
"""

from __future__ import annotations

import os

import pytest

from agent.workspace.patcher import PROTECTED_NAMES, PatchError, Workspace


def _symlink_or_skip(link: os.PathLike | str, target: os.PathLike | str) -> None:
    """Create a symlink, skipping the test if the OS/user can't (Windows priv.)."""
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as exc:  # pragma: no cover - env dependent
        pytest.skip(f"symlinks unavailable in this environment: {exc}")


# ── symlink escape ────────────────────────────────────────────────────────────

def test_read_through_symlink_to_outside_is_blocked(tmp_path):
    # A symlink whose target is outside the root must not leak that file. Because
    # _resolve() calls Path.resolve() (which follows the link), the escape is
    # caught by the containment check — the important property is that the secret
    # is never returned, whichever guard fires.
    ws = Workspace(tmp_path)
    secret = tmp_path.parent / "outside_secret.txt"
    secret.write_text("top secret\n", encoding="utf-8")
    _symlink_or_skip(tmp_path / "link.py", secret)
    with pytest.raises(PatchError, match="escapes workspace|symlink"):
        ws.read("link.py")


def test_file_tree_skips_symlinks(tmp_path):
    ws = Workspace(tmp_path)
    (tmp_path / "real.py").write_text("x\n", encoding="utf-8")
    _symlink_or_skip(tmp_path / "link.py", tmp_path / "real.py")
    tree = ws.file_tree()
    assert "real.py" in tree
    assert "link.py" not in tree


def test_symlinked_directory_escape_is_not_followed_into(tmp_path):
    # A symlinked subdir pointing outside must not let a write land outside root.
    outside = tmp_path.parent / "outside_dir"
    outside.mkdir(exist_ok=True)
    ws = Workspace(tmp_path)
    _symlink_or_skip(tmp_path / "escape", outside)
    # The resolved real path of escape/pwned.py lives outside root → rejected.
    with pytest.raises(PatchError, match="escapes workspace"):
        ws.propose_write("escape/pwned.py", "owned")


# ── nested protected directories / secret names ───────────────────────────────

def test_rejects_nested_git_directory(tmp_path):
    ws = Workspace(tmp_path)
    with pytest.raises(PatchError, match="protected"):
        ws.propose_write("sub/.git/config", "[core]\n")


@pytest.mark.parametrize("name", sorted(PROTECTED_NAMES))
def test_rejects_each_protected_name(tmp_path, name):
    ws = Workspace(tmp_path)
    with pytest.raises(PatchError, match="protected"):
        ws._resolve(name)


def test_rejects_protected_name_in_subdir(tmp_path):
    ws = Workspace(tmp_path)
    with pytest.raises(PatchError, match="protected"):
        ws._resolve("nested/dir/id_rsa")


# ── traversal variants ────────────────────────────────────────────────────────

def test_rejects_midpath_traversal(tmp_path):
    ws = Workspace(tmp_path)
    with pytest.raises(PatchError, match="escapes workspace"):
        ws.propose_write("a/b/../../../secret.py", "x")


def test_apply_reresolves_and_blocks_escape(tmp_path):
    # Defense in depth: even a hand-built proposal with an escaping path must be
    # rejected at apply() time (apply re-resolves every change).
    from agent.workspace.patcher import FileChange, PatchProposal

    ws = Workspace(tmp_path)
    bad = PatchProposal(changes=[FileChange(path="../evil.py", old_content="",
                                            new_content="x", is_new_file=True)])
    with pytest.raises(PatchError, match="escapes workspace"):
        ws.apply(bad)


# ── happy path (sanity that the guards don't block legitimate work) ───────────

def test_legit_nested_write_and_rollback(tmp_path):
    ws = Workspace(tmp_path)
    proposal = ws.propose_patch({"pkg/mod.py": "VALUE = 1\n"})
    ws.apply(proposal)
    assert (tmp_path / "pkg" / "mod.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    ws.rollback()
    assert not (tmp_path / "pkg" / "mod.py").exists()
