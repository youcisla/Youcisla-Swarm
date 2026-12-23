from app.accounts.login import login


def test_login_refuses_unknown_people():
    assert login("nobody@example.com", "x") is None
