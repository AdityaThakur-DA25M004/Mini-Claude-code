from user import User, Profile, get_user_email


def test_with_profile():
    u = User("Alice", Profile("alice@example.com"))
    assert get_user_email(u) == "alice@example.com"


def test_without_profile():
    u = User("Bob")
    # Should return "" but raises AttributeError
    assert get_user_email(u) == ""