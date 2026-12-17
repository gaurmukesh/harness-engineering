DISCOUNT_CODES = {
    "SAVE10": 0.10,
}


def apply_discount(amount: float, code: str | None) -> float:
    """Apply a discount code to a pre-tax amount. Raises ValueError for unknown codes."""
    if code is None:
        return amount
    if code not in DISCOUNT_CODES:
        raise ValueError(f"Invalid discount code: {code!r}")
    return round(amount * (1 - DISCOUNT_CODES[code]), 2)
