"""Static code-quality metrics — cyclomatic complexity, LOC, maintainability.

Uses ``radon`` when available; falls back to line-counting so the reviewer
pipeline never crashes in environments without radon installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class FunctionComplexity:
    """Complexity breakdown for one function or method."""

    name: str
    complexity: int          # McCabe cyclomatic complexity
    rank: str                # A–F  (A = simple, F = very complex)
    lineno: int


@dataclass(slots=True)
class CodeMetrics:
    """Aggregate quality metrics for a source file or snippet."""

    loc: int                                    # lines of code (non-blank, non-comment)
    sloc: int                                   # source lines of code
    comments: int                               # comment lines
    blank: int                                  # blank lines
    avg_complexity: float                       # mean McCabe complexity across all functions
    max_complexity: int                         # worst-case complexity
    maintainability_index: float                # 0–100 (100 = perfect)
    functions: list[FunctionComplexity] = field(default_factory=list)
    radon_available: bool = True


def _rank(complexity: int) -> str:
    if complexity <= 5:
        return "A"
    if complexity <= 10:
        return "B"
    if complexity <= 15:
        return "C"
    if complexity <= 20:
        return "D"
    if complexity <= 25:
        return "E"
    return "F"


def _fallback_metrics(source: str) -> CodeMetrics:
    """Line-counting fallback used when radon is not installed."""
    lines = source.splitlines()
    blank = sum(1 for line in lines if not line.strip())
    comments = sum(1 for line in lines if line.strip().startswith("#"))
    sloc = len(lines) - blank - comments
    # Rough complexity: count branching keywords
    branch_kws = ("if ", "elif ", "for ", "while ", "except ", "with ", "and ", "or ")
    complexity = sum(line.lstrip().startswith(kw) for line in lines for kw in branch_kws) + 1
    return CodeMetrics(
        loc=len(lines) - blank,
        sloc=sloc,
        comments=comments,
        blank=blank,
        avg_complexity=float(complexity),
        max_complexity=complexity,
        maintainability_index=max(0.0, 100.0 - complexity * 2),
        functions=[],
        radon_available=False,
    )


def analyse(source: str) -> CodeMetrics:
    """Compute code-quality metrics for a Python source string.

    Args:
        source: Python source code as a string.

    Returns:
        CodeMetrics with complexity, LOC, and maintainability data.
    """
    try:
        from radon.complexity import cc_visit
        from radon.metrics import mi_visit
        from radon.raw import analyze
    except ImportError:
        return _fallback_metrics(source)

    try:
        raw = analyze(source)
        cc_results = cc_visit(source)
        mi_score = mi_visit(source, multi=True)

        functions = [
            FunctionComplexity(
                name=block.name,
                complexity=block.complexity,
                rank=_rank(block.complexity),
                lineno=block.lineno,
            )
            for block in cc_results
        ]
        complexities = [b.complexity for b in cc_results]
        return CodeMetrics(
            loc=raw.loc,
            sloc=raw.sloc,
            comments=raw.comments,
            blank=raw.blank,
            avg_complexity=round(sum(complexities) / len(complexities), 2) if complexities else 1.0,
            max_complexity=max(complexities) if complexities else 1,
            maintainability_index=round(float(mi_score), 2),
            functions=functions,
            radon_available=True,
        )
    except Exception:
        return _fallback_metrics(source)
