class HttpClient:
    def __init__(self, base_url: str):
        self.base_url = base_url

    def get(self, path: str) -> dict:
        return {"url": self.base_url + path}

    def post(self, path: str, data: dict) -> dict:
        return {"url": self.base_url + path, "data": data}
