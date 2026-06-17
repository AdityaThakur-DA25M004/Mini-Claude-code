"""CLI for the patch workflow: propose → preview → approve → apply → test.

Usage
-----
    python -m scripts.patch_cli <workspace_root> <file_path>

Reads new content from stdin, shows a diff, asks for confirmation,
applies the change, and runs the test suite (rolling back on failure).
"""

from __future__ import annotations

import sys

from agent.workspace.patcher import Workspace
from agent.workspace.test_runner import apply_patch_and_test


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: python -m scripts.patch_cli <workspace_root> <file_path>")
        sys.exit(1)

    root, file_path = sys.argv[1], sys.argv[2]
    ws = Workspace(root)

    print(f"Enter new content for {file_path} (Ctrl-D to finish):")
    new_content = sys.stdin.read()

    proposal = ws.propose_patch({file_path: new_content}, summary=f"Edit {file_path}")
    print("\n=== Proposed diff ===")
    print(proposal.preview())

    files, added, removed = proposal.total_stat()
    print(f"\n{files} file(s), +{added} −{removed} lines")

    answer = input("Apply this patch and run tests? [y/N] ").strip().lower()
    if answer != "y":
        print("Aborted.")
        return

    result, written, rolled = apply_patch_and_test(ws, proposal)
    print(f"\n{result.summary}")
    if rolled:
        print("Changes were rolled back because tests failed.")
        print(result.stdout[-1000:] or result.stderr[-1000:])
    else:
        print(f"Applied: {', '.join(written)}")


if __name__ == "__main__":
    main()
