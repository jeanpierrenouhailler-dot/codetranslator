from geometry import hypotenuse
from operations import add, quotient


def test_add() -> None:
    assert add(2, 2) == 4


def test_quotient_floors_negative_values() -> None:
    assert quotient(-7, 2) == -4, "la division entière arrondit vers le bas"


def test_hypotenuse() -> None:
    assert hypotenuse(6, 8) == 10
