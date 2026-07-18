"""Ground-truth test for HumanEval/3 (HumanEval).

Imports the candidate implementation from solution.py and runs the dataset's
own check() assertions. Passes iff the implementation is correct.
"""
from solution import below_zero as _candidate

METADATA = {
    'author': 'jt',
    'dataset': 'test'
}


def check(candidate):
    assert candidate([]) == False
    assert candidate([1, 2, -3, 1, 2, -3]) == False
    assert candidate([1, 2, -4, 5, 6]) == True
    assert candidate([1, -1, 2, -2, 5, -5, 4, -4]) == False
    assert candidate([1, -1, 2, -2, 5, -5, 4, -5]) == True
    assert candidate([1, -2, 2, -2, 5, -5, 4, -4]) == True


def test_humaneval():
    check(_candidate)
