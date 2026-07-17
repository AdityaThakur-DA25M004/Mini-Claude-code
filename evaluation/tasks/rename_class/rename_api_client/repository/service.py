from client import HttpClient


class UserService:
    def __init__(self):
        self.client: HttpClient = HttpClient("https://api.example.com")

    def get_user(self, user_id: str) -> dict:
        return self.client.get(f"/users/{user_id}")
