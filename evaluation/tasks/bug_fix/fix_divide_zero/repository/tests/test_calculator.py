from calculator import calculate_average


def test_normal():
    assert calculate_average([1, 2, 3]) == 2.0


def test_empty():
    # This should return 0.0 but currently raises ZeroDivisionError
    result = calculate_average([])
    assert result == 0.0
