from models import AppUser


def register(user: AppUser) -> dict:
    return user.to_dict()


def update(old: AppUser, new: AppUser) -> AppUser:
    old.name = new.name
    old.email = new.email
    return old
