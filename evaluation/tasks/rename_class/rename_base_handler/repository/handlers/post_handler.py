from handler import RequestProcessor


class PostHandler(RequestProcessor):
    def handle(self, request: dict) -> dict:
        super().validate(request)
        return {"status": 201, "body": request.get("body", {})}
