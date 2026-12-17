from pathlib import Path

Path("checkout/checkout.py").write_text('''from checkout.pricing import apply_tax

def checkout(cart):
    return apply_tax(cart.subtotal())
''')

Path("checkout/pricing.py").write_text('''TAX_RATE = 0.08

def apply_tax(amount: float) -> float:
    return round(amount * (1 + TAX_RATE), 2)
''')

for f in ["checkout/discounts.py", "pricing.py"]:
    Path(f).unlink(missing_ok=True)

print("Reset done.")