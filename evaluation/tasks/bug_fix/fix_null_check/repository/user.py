class Profile:
    def __init__(self, email: str):
        self.email = email

class User:
    def __init__(self, name: str, profile=None):
        self.name = name
        self.profile = profile

def get_user_email(user: User) -> str:
    if user.profile is None:
        return ""
    if hasattr(user.profile, 'email'):
        return user.profile.email
    return ""