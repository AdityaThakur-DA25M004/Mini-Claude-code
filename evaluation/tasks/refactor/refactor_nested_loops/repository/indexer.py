class Item:
    def __init__(self, name: str, value):
        self.name = name
        self.value = value

def build_index(items: list) -> dict:
    return {item.name: item for item in items}
