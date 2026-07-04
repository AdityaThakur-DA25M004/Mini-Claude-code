"""Shared path/bootstrap constants for the Streamlit UI.

Importing this module guarantees the project root is on ``sys.path`` (so pages
in ``ui/pages/`` can ``import ui.services...`` regardless of how Streamlit
launched them) and exposes the canonical index locations used across pages.
"""

from __future__ import annotations

import sys
from pathlib import Path


def find_project_root() -> Path:
    """Find the project root by walking up until a known marker is seen.

    Mirrors the original ``_find_project_root`` in ``ui/app.py`` so path
    resolution is byte-identical to the pre-refactor behavior.
    """
    here = Path(__file__).resolve()
    for candidate in [here.parent.parent, here.parent, *here.parents]:
        if (candidate / "repo_index").exists() or (candidate / "config.py").exists():
            return candidate
    return here.parent.parent


PROJECT_ROOT: Path = find_project_root()

# Ensure `import ui.*` / `import agent.*` resolve even if Streamlit only put the
# entrypoint directory on sys.path.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

INDEX_DIR: Path = PROJECT_ROOT / "repo_index"
STORE_PATH: Path = INDEX_DIR / "store.pkl"
RUNS_DIR: Path = PROJECT_ROOT / "runs"
