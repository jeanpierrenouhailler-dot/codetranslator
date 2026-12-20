import app.catalog.prices
from app.catalog import DISCOUNT_THRESHOLD as THRESHOLD


def line_amount(price: int, quantity: int) -> int:
    gross = price * quantity
    if quantity >= THRESHOLD:
        return gross - gross * app.catalog.prices.DISCOUNT_PERCENT // 100
    return gross


def label(quantity: int) -> str:
    if quantity == 1:
        return "article"
    elif quantity == 0:
        return "vide"
    else:
        return "articles"
