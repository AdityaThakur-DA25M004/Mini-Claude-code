class AuthManager:
    def __init__(self):
        self.users = {}

    def login(self, username: str, password: str) -> bool:
        return username == "admin" and password == "password"

    def logout(self) -> bool:
        return True
