import math


def deviation(a: float, b: float) -> float:
    mean = (a + b) / 2
    return math.sqrt(((a - mean) ** 2 + (b - mean) ** 2) / 2)
