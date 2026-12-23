"""Giving money back."""


def can_refund(order):
    return order["state"] == "paid"


def refund_order(order):
    if can_refund(order):
        order["state"] = "refunded"
    return order
