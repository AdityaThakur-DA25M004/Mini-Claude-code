from indexer import Item, build_index


def test_build_index():
    items = [Item("a", 1), Item("b", 2), Item("c", 3)]
    idx = build_index(items)
    assert idx["a"].value == 1
    assert idx["b"].value == 2
    assert len(idx) == 3
