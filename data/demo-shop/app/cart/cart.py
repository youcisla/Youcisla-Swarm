"""What a visitor wants to buy."""


class Cart:
    def __init__(self):
        self.lines = []

    def add(self, price, quantity=1):
        self.lines.append((price, quantity))

    def total(self):
        return sum(price * quantity for price, quantity in self.lines)
