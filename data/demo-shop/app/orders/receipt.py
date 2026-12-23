"""The mail after a purchase."""


def receipt_text(order):
    return f"You paid {order['amount']}."
