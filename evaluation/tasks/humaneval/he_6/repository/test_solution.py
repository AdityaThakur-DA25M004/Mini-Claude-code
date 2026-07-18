"""Ground-truth test for HumanEval/6 (HumanEval).

Imports the candidate implementation from solution.py and runs the dataset's
own check() assertions. Passes iff the implementation is correct.
"""
from solution import parse_nested_parens as _candidate

METADATA = {
    'author': 'jt',
    'dataset': 'test'
}


def check(candidate):
    assert candidate('(()()) ((())) () ((())()())') == [2, 3, 1, 3]
    assert candidate('() (()) ((())) (((())))') == [1, 2, 3, 4]
    assert candidate('(()(())((())))') == [4]


def test_humaneval():
    check(_candidate)
