from auth import AuthManager


class UserManager:
    def __init__(self):
        self.auth = AuthManager()

    def authenticate_user(self):
        return self.auth.login("admin", "password")
