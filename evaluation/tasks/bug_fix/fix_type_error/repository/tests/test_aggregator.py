from aggregator import aggregate


def test_normal():
    assert aggregate([1, 2, 3]) == 6


def test_empty():
    assert aggregate([]) == 0


def test_with_none():
    # Should filter None and sum remaining elements
    assert aggregate([1, None, 3]) == 4