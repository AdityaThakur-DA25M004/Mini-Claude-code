"""Shared helpers for the Repository Advisor (Repository Intelligence 2.0).

These are deterministic, dependency-light utilities used by
:mod:`agent.repository.advisor`, :mod:`agent.repository.coverage`, and
:mod:`agent.repository.exploration`. Kept in one place so the three components
agree on how paths are normalized, how "explored" is matched against the
execution evidence graph, and how structural importance is scored.
"""

from __future__ import annotations

from agent.repository.call_graph import CallGraph
from agent.repository.import_graph import ImportGraph
from agent.repository.models import RepositorySnapshot


def normalize_path(path: str) -> str:
    """Lower-case, forward-slash form for cross-platform, cross-source matching."""
    return path.replace("\\", "/").lower().strip()


def explored_file_tokens(explored: set[str] | None) -> set[str]:
    """Normalized file tokens from execution-evidence node ids (``file:<path>``).

    The reasoning loop's evidence graph records nodes like ``file:agent/loop.py``
    extracted from *tool-output text*, which may be relative or a bare basename,
    while a snapshot stores resolved absolute paths. We keep the raw token so
    :func:`is_explored` can do suffix/basename matching.
    """
    tokens: set[str] = set()
    for node in explored or set():
        if node.startswith("file:"):
            tokens.add(normalize_path(node[len("file:"):]))
    return tokens


def explored_symbol_names(explored: set[str] | None) -> set[str]:
    """Simple symbol names recorded as explored (``symbol:<name>`` nodes)."""
    return {
        node[len("symbol:"):].lower()
        for node in (explored or set())
        if node.startswith("symbol:")
    }


def is_explored(file_path: str, tokens: set[str]) -> bool:
    """True when *file_path* matches any explored token by suffix or basename.

    Heuristic on purpose: the evidence graph and the snapshot describe files with
    different path shapes, so we accept a match when either path is a suffix of
    the other, or the basenames agree.
    """
    if not tokens:
        return False
    norm = normalize_path(file_path)
    base = norm.rsplit("/", 1)[-1]
    for tok in tokens:
        if not tok:
            continue
        if norm.endswith(tok) or tok.endswith(norm) or tok == base or tok.rsplit("/", 1)[-1] == base:
            return True
    return False


def is_test_file(file_path: str) -> bool:
    """True when a path looks like a test module.

    Matches on the *basename* and on whole path *segments* (not raw substrings),
    so an incidental ``test`` in a parent directory — e.g. a pytest tmp dir like
    ``test_foo0/`` — does not misclassify ordinary source files.
    """
    norm = normalize_path(file_path)
    base = norm.rsplit("/", 1)[-1]
    if base.startswith("test_") or base.endswith("_test.py") or base == "conftest.py":
        return True
    return "tests" in norm.split("/")


def module_of(file_path: str, snapshot: RepositorySnapshot) -> str:
    """Return the dotted module name a snapshot recorded for *file_path*."""
    for rf in snapshot.files:
        if rf.file_path == file_path:
            return rf.module_name
    return ""


def file_centrality(
    snapshot: RepositorySnapshot,
    import_graph: ImportGraph | None = None,
    call_graph: CallGraph | None = None,
) -> dict[str, float]:
    """Score every file's structural importance in ``[0, ~1+]``.

    Combines three signals, each capped so no single one dominates:

    * incoming imports — how many modules depend on this file (fan-in);
    * symbol count     — how much API surface the file defines;
    * call fan-in      — how often this file's symbols are called elsewhere.
    """
    scores: dict[str, float] = {}
    for rf in snapshot.files:
        incoming = len(import_graph.incoming(rf.module_name)) if import_graph and rf.module_name else 0
        sym_count = len(rf.symbols)
        callers = 0
        if call_graph is not None:
            for sym in rf.symbols:
                callers += len(call_graph.callers_of(sym.name))
        score = (
            min(0.5, incoming * 0.08)
            + min(0.3, sym_count * 0.02)
            + min(0.3, callers * 0.03)
        )
        scores[rf.file_path] = round(score, 4)
    return scores
