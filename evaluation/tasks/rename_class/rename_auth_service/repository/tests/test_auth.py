from auth import AuthManager


def test_login():
    service = AuthManager()
    assert service.login("admin", "password")
