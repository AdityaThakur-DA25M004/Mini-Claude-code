def aggregate(records: list) -> int:
    # Filter out None and ensure the remaining elements are numeric before summing.
    numeric_records = [r for r in records if isinstance(r, (int, float))]
    if not numeric_records:
        return 0
    return sum(numeric_records)