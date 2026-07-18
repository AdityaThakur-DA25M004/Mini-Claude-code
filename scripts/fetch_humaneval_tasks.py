"""Download the HumanEval dataset and materialise problems as benchmark tasks.

HumanEval (Chen et al., 2021) is the standard real-world code-generation
benchmark: 164 hand-written Python problems, each a function signature + docstring
plus an executable ``check(candidate)`` test. That executable test is exactly the
ground truth the benchmark grader needs, so materialising HumanEval gives the
execution-mode sweep *real* correctness (pass/fail with variance), not the toy
hand-authored fixtures.

Each problem ``HumanEval/<k>`` becomes a task at
``evaluation/tasks/humaneval/he_<k>/`` in the same on-disk shape the loader and
grader already understand::

    he_<k>/
      task.json                     # id/category/description
      expected.json                 # {"success": true}
      repository/
        solution.py                 # the prompt stub (function to implement)
        test_solution.py            # imports solution + runs check() (ground truth)

It also writes a ``benchmark/suites/humaneval.json`` suite pinning the materialised
task ids. Usage::

    python scripts/fetch_humaneval_tasks.py --limit 12 --modes baseline,full_pipeline
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TASKS_DIR = REPO_ROOT / "evaluation" / "tasks" / "humaneval"
SUITES_DIR = REPO_ROOT / "benchmark" / "suites"

TASK_JSON_TEMPLATE = {
    "category": "code_generation",
    "difficulty": "medium",
    "repository": "./repository",
    "expected": "expected.json",
    "schema_version": 1,
}

TEST_TEMPLATE = '''\
"""Ground-truth test for {task_id} (HumanEval).

Imports the candidate implementation from solution.py and runs the dataset's
own check() assertions. Passes iff the implementation is correct.
"""
from solution import {entry_point} as _candidate

{test_body}


def test_humaneval():
    check(_candidate)
'''


def _slug(task_id: str) -> str:
    # "HumanEval/12" -> "he_12"
    num = task_id.split("/")[-1]
    return f"he_{num}"


def _description(entry_point: str) -> str:
    return (
        f"Implement the function `{entry_point}` in solution.py. The file contains "
        f"the function signature and a docstring specifying the required behaviour "
        f"(including doctest-style examples). Edit solution.py so the function is "
        f"fully implemented and behaves exactly as documented. Do not rename the "
        f"function or change its signature."
    )


def materialise(problem: dict, dest_root: Path) -> str:
    task_id = problem["task_id"]
    entry_point = problem["entry_point"]
    slug = _slug(task_id)
    task_dir = dest_root / slug
    repo = task_dir / "repository"
    repo.mkdir(parents=True, exist_ok=True)

    # solution.py = the prompt stub (signature + docstring, empty body).
    (repo / "solution.py").write_text(problem["prompt"], encoding="utf-8")

    # test_solution.py = dataset check() run against the imported candidate.
    test_body = problem["test"].strip()
    (repo / "test_solution.py").write_text(
        TEST_TEMPLATE.format(task_id=task_id, entry_point=entry_point, test_body=test_body),
        encoding="utf-8",
    )

    task_json = {
        "id": slug,
        **TASK_JSON_TEMPLATE,
        "description": _description(entry_point),
        "tags": ["humaneval", "code-generation", entry_point],
        "source": task_id,
    }
    (task_dir / "task.json").write_text(json.dumps(task_json, indent=2) + "\n", encoding="utf-8")
    (task_dir / "expected.json").write_text(
        json.dumps({"success": True, "notes": f"{task_id} check() passes"}) + "\n",
        encoding="utf-8",
    )
    return slug


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=12, help="How many problems to materialise")
    ap.add_argument("--offset", type=int, default=0, help="Skip the first N problems")
    ap.add_argument(
        "--stratified",
        type=int,
        default=0,
        help="Materialise N problems spread evenly across the whole dataset "
        "(overrides --limit/--offset). Spans easy→hard for a representative sweep.",
    )
    ap.add_argument(
        "--modes",
        default="baseline,full_pipeline",
        help="Comma-separated modes to pin in the generated suite",
    )
    args = ap.parse_args()

    from datasets import load_dataset  # deferred: heavy import, only needed here

    print("Downloading HumanEval (openai_humaneval) ...")
    ds = load_dataset("openai_humaneval", split="test")
    all_problems = list(ds)
    if args.stratified > 0:
        n = min(args.stratified, len(all_problems))
        last = len(all_problems) - 1
        # Evenly spaced indices across the full range (deterministic, spans the
        # difficulty spectrum rather than only the easy front of the dataset).
        idxs = sorted({round(i * last / (n - 1)) for i in range(n)}) if n > 1 else [0]
        problems = [all_problems[i] for i in idxs]
    else:
        problems = all_problems[args.offset : args.offset + args.limit]

    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    slugs: list[str] = []
    for prob in problems:
        slug = materialise(prob, TASKS_DIR)
        slugs.append(slug)
        print(f"  materialised {prob['task_id']} -> evaluation/tasks/humaneval/{slug}/")

    SUITES_DIR.mkdir(parents=True, exist_ok=True)
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    suite_name = "humaneval_strat" if args.stratified > 0 else "humaneval"
    suite = {
        "name": suite_name,
        "description": (
            f"{len(slugs)} real HumanEval problems (ground-truth pytest grading) "
            f"across the selected modes."
        ),
        "task_ids": slugs,
        "modes": modes,
        "schema_version": 1,
    }
    suite_path = SUITES_DIR / f"{suite_name}.json"
    suite_path.write_text(json.dumps(suite, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote suite {suite_path} ({len(slugs)} tasks x modes={modes})")
    print(f"Run it with:  python -m benchmark --suite {suite_name} --out runs/benchmarks/{suite_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
