levels: list[int] = [4, 25, 0]


def available(product: int, quantity: int) -> bool:
    return levels[product] >= quantity


def remove(product: int, quantity: int) -> None:
    levels[product] -= quantity
