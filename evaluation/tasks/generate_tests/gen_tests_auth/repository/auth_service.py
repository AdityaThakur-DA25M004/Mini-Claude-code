from exceptions import AuthError, UserNotFoundError
import secrets

_USERS = {
    "admin": "correct_password",
    "alice": "alice123",
}


class AuthService:
    def login(self, username: str, password: str) -> str:
        if not username:
            raise ValueError("Username cannot be empty")
        if username not in _USERS:
            raise UserNotFoundError(f"User '{username}' not found")
        if _USERS[username] != password:
            raise AuthError("Invalid password")
        return secrets.token_hex(16)
