def calculate_total(subtotal, tax_rate, discount_code=None):
    discount = 0
    if discount_code is not None:
        if discount_code != "SAVE10":
            raise ValueError("Invalid discount code")
        discount = subtotal * 0.10

    discounted_subtotal = subtotal - discount
    tax = discounted_subtotal * tax_rate
    return discounted_subtotal + tax
