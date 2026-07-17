from auth import AuthManager


def authenticate():
    service = AuthManager()
    return service.login("admin", "password")
