import pytest
from checkout.cart import Cart
from checkout.checkout import checkout


def make_cart():
    c = Cart()
    c.add_item("book", 20.0, 2)   # subtotal 40
    return c


def test_no_code():
    assert checkout(make_cart()) == 43.2


def test_save10_discount():
    assert checkout(make_cart(), "SAVE10") == 38.88   # 40 * 0.9 = 36, then 8% tax


def test_invalid_code():
    with pytest.raises(ValueError):
        checkout(make_cart(), "BOGUS")