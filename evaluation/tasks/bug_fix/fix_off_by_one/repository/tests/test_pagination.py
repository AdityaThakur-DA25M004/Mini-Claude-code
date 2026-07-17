from pagination import get_page

items = list(range(10))


def test_first_page():
    # page=1 should return [0,1,2] but returns [3,4,5] due to off-by-one
    assert get_page(items, 1, 3) == [0, 1, 2]


def test_second_page():
    assert get_page(items, 2, 3) == [3, 4, 5]