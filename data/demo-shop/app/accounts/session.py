"""Signed-in visitors."""


class Session:
    def __init__(self, user_id):
        self.user_id = user_id
        self.open = True

    def renew(self):
        self.open = True

    def close(self):
        self.open = False


def start_session(user_id):
    return Session(user_id)


def end_session(session):
    session.close()
