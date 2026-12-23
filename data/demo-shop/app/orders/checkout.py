"""From cart to order."""


def create_order(cart, session):
    return {"user": session.user_id, "amount": cart.total(), "state": "new"}


def checkout(cart, session):
    return create_order(cart, session)
