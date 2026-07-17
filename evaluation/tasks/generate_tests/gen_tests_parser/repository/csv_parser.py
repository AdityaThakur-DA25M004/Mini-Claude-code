import csv
from pathlib import Path
from exceptions import ParseError


class CsvParser:
    def __init__(self, required_columns: list = None):
        self.required_columns = required_columns or []

    def parse(self, file_path: str) -> list:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        with open(path, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        if not rows:
            return []
        for col in self.required_columns:
            if col not in rows[0]:
                raise ParseError(f"Missing required column: {col}")
        return rows
