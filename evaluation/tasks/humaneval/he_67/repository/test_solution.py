"""Ground-truth test for HumanEval/67 (HumanEval).

Imports the candidate implementation from solution.py and runs the dataset's
own check() assertions. Passes iff the implementation is correct.
"""
from solution import fruit_distribution as _candidate

def check(candidate):

    # Check some simple cases
    assert candidate("5 apples and 6 oranges",19) == 8
    assert candidate("5 apples and 6 oranges",21) == 10
    assert candidate("0 apples and 1 oranges",3) == 2
    assert candidate("1 apples and 0 oranges",3) == 2
    assert candidate("2 apples and 3 oranges",100) == 95
    assert candidate("2 apples and 3 oranges",5) == 0
    assert candidate("1 apples and 100 oranges",120) == 19


def test_humaneval():
    check(_candidate)
