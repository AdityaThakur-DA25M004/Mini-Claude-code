class RequestProcessor:
    def handle(self, request: dict) -> dict:
        raise NotImplementedError

    def validate(self, request: dict) -> bool:
        return "method" in request and "path" in request
