"""Reset Mini Claude Code local state (multi-repo aware).

Usage:
    python scripts/reset_state.py --all -y       # wipe everything
    python scripts/reset_state.py --index -y     # wipe the whole multi-repo index
    python scripts/reset_state.py --memory -y    # wipe chat memory
    python scripts/reset_state.py --runs -y      # wipe run history
    python scripts/reset_state.py --dry-run --all

To remove ONE repo from the index (keeping the others), use the 🗑 Remove
button in the Repository tab, or call repo_loader.remove_repo_from_index().
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

TARGETS = {
    "index": [PROJECT_ROOT / "repo_index"],  # whole multi-repo index dir
    "memory": [PROJECT_ROOT / ".cache" / "memory.sqlite"],
    "runs": [PROJECT_ROOT / ".cache" / "runs.sqlite"],
}


def _force_remove_readonly(func, path, exc_info):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _remove(path: Path, dry_run: bool) -> bool:
    if not path.exists():
        print(f"  - {path}  (already gone)")
        return False
    if dry_run:
        print(f"  - {path}  [dry-run]")
        return True
    try:
        if path.is_dir():
            shutil.rmtree(path, onerror=_force_remove_readonly)
            if path.exists():
                raise OSError(f"some files survived in {path}")
        else:
            try:
                path.unlink()
            except PermissionError:
                os.chmod(path, stat.S_IWRITE)
                path.unlink()
        print(f"  - {path}  removed")
        return True
    except OSError as exc:
        print(f"  ! {path}  FAILED: {exc}")
        return False


def reset_group(name: str, dry_run: bool, force: bool) -> None:
    paths = TARGETS[name]
    print(f"\n{name}:")
    if not force and not dry_run:
        present = [p for p in paths if p.exists()]
        if not present:
            print("  (nothing to remove)")
            return
        ans = input(f"  Delete '{name}'? [y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            print("  skipped")
            return
    for p in paths:
        _remove(p, dry_run)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--index", action="store_true")
    parser.add_argument("--memory", action="store_true")
    parser.add_argument("--runs", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("-y", "--yes", action="store_true")
    args = parser.parse_args()

    if args.all:
        selected = list(TARGETS)
    else:
        selected = [n for n in ("index", "memory", "runs") if getattr(args, n)] or list(TARGETS)

    print(f"Project root: {PROJECT_ROOT}")
    if args.dry_run:
        print("Mode: DRY RUN")
    for name in selected:
        reset_group(name, dry_run=args.dry_run, force=args.yes or args.all)
    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())