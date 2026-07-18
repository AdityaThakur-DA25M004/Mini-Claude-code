"""Ground-truth test for HumanEval/2 (HumanEval).

Imports the candidate implementation from solution.py and runs the dataset's
own check() assertions. Passes iff the implementation is correct.
"""
from solution import truncate_number as _candidate

METADATA = {
    'author': 'jt',
    'dataset': 'test'
}


def check(candidate):
    assert candidate(3.5) == 0.5
    assert abs(candidate(1.33) - 0.33) < 1e-6
    assert abs(candidate(123.456) - 0.456) < 1e-6


def test_humaneval():
    check(_candidate)
