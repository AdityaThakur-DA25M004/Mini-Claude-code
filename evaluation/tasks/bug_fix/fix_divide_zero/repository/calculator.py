def calculate_average(values: list) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)