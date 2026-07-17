from models import AppUser


def create_user_model(name: str, email: str) -> AppUser:
    return AppUser(name, email)


def clone_user_model(user: AppUser) -> AppUser:
    return AppUser(user.name, user.email)
