"""Signing in."""

from .session import start_session
from .users import find_user


def check_password(user, password):
    return user is not None and user.matches(password)


def login(email, password):
    user = find_user(email)
    return start_session(user.id) if check_password(user, password) else None
