from handler import RequestProcessor


class GetHandler(RequestProcessor):
    def handle(self, request: dict) -> dict:
        assert isinstance(self, RequestProcessor)
        return {"status": 200, "path": request["path"]}
