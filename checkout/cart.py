class Cart:
    def __init__(self):
        self.items = []  # list of (name, price, qty)

    def add_item(self, name, price, qty=1):
        self.items.append((name, price, qty))

    def subtotal(self) -> float:
        return round(sum(p * q for _, p, q in self.items), 2)