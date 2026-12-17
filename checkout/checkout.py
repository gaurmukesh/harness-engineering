from checkout.discounts import apply_discount
from checkout.pricing import apply_tax


def checkout(cart, code=None):
    return apply_tax(apply_discount(cart.subtotal(), code))
