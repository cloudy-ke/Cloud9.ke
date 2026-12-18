"""Small helpers for the session-based cart."""


def get_cart(session):
    cart = {}
    for key, value in (session.get('cart') or {}).items():
        try:
            product_id = int(key)
            quantity = int(value)
        except (TypeError, ValueError):
            continue
        if quantity > 0:
            cart[str(product_id)] = quantity
    return cart


def save_cart(session, cart):
    cleaned = {}
    for key, value in cart.items():
        try:
            quantity = int(value)
        except (TypeError, ValueError):
            continue
        if quantity > 0:
            cleaned[str(int(key))] = quantity
    session['cart'] = cleaned
    session.modified = True
