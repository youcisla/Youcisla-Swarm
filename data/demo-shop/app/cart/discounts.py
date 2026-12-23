"""Money off."""


def discount_for(code):
    return {"WELCOME": 0.1}.get(code, 0)


def discounted_total(cart, code):
    return round(cart.total() * (1 - discount_for(code)))
