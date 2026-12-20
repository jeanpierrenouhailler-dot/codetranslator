from app.invoices import label, line_amount
from app.orders import total


def test_discount_applies_from_threshold() -> None:
    assert line_amount(100, 9) == 900
    assert line_amount(100, 10) == 950


def test_total() -> None:
    assert total([0, 1], [1, 2]) == 1900


def test_label() -> None:
    assert label(1) == "article"
