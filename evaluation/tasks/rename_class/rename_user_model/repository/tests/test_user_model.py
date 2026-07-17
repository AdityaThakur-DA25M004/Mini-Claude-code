from models import AppUser
from factory import create_user_model


def test_create():
    user = AppUser("Alice", "alice@example.com")
    assert user.name == "Alice"


def test_factory():
    user = create_user_model("Bob", "bob@example.com")
    assert isinstance(user, AppUser)
