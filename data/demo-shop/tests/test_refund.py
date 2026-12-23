from app.orders.refund import refund_order


def test_only_paid_orders_are_refunded():
    assert refund_order({"state": "new"})["state"] == "new"
