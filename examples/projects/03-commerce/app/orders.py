from typing import List

from . import invoices
from .catalog import available, remove, unit_price


def total(products: List[int], quantities: List[int]) -> int:
    amount = 0
    for i in range(len(products)):
        amount += invoices.line_amount(unit_price(products[i]), quantities[i])
    return amount


def place(product: int, quantity: int) -> int:
    if not available(product, quantity):
        raise ValueError("stock insuffisant")
    remove(product, quantity)
    return total([product], [quantity])
