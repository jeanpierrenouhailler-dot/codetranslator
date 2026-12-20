"""Opérations arithmétiques de base."""


def add(a: int, b: int) -> int:
    return a + b


def quotient(total: int, parts: int, extra: int = 0) -> int:
    """Division entière par (parts + extra)."""
    return total // (parts + extra)


def countdown_sum(start: int) -> int:
    total = 0
    for value in range(start, 0, -1):
        total += value
    return total
