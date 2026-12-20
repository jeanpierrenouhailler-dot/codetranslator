from math import sqrt as racine

import operations

SCALE: int = 2


def squared(value: int) -> int:
    return value ** 2


def hypotenuse(a: int, b: int) -> int:
    return int(racine(operations.add(squared(a), squared(b))))


def scaled(value: int) -> int:
    return value * SCALE
