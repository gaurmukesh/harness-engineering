TAX_RATE = 0.08

def apply_tax(amount: float) -> float:
    return round(amount * (1 + TAX_RATE), 2)
