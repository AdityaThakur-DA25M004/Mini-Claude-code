from handler import RequestProcessor


def dispatch(handler: RequestProcessor, request: dict) -> dict:
    if not isinstance(handler, RequestProcessor):
        raise TypeError("Expected RequestProcessor")
    return handler.handle(request)
