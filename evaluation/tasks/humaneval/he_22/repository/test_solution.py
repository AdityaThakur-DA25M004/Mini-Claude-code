"""Ground-truth test for HumanEval/22 (HumanEval).

Imports the candidate implementation from solution.py and runs the dataset's
own check() assertions. Passes iff the implementation is correct.
"""
from solution import filter_integers as _candidate

METADATA = {
    'author': 'jt',
    'dataset': 'test'
}


def check(candidate):
    assert candidate([]) == []
    assert candidate([4, {}, [], 23.2, 9, 'adasd']) == [4, 9]
    assert candidate([3, 'c', 3, 3, 'a', 'b']) == [3, 3, 3]


def test_humaneval():
    check(_candidate)
