from __future__ import annotations

DISCOUNT_THRESHOLD: int = 10
DISCOUNT_PERCENT: int = 5

_prices: list[int] = [1200, 350, 90]


def unit_price(product: int) -> int:
    """Prix en centimes."""
    return _prices[product]
