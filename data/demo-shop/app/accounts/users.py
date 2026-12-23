"""People with an account."""

import hmac

USERS = {}


class User:
    def __init__(self, id, email, password_hash):
        self.id = id
        self.email = email
        self.password_hash = password_hash

    def matches(self, password_hash):
        return hmac.compare_digest(self.password_hash, password_hash)


def find_user(email):
    return USERS.get(email.lower())
