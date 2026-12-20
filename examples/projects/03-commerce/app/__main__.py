from app.invoices import label
from app.orders import place, total


def attempt(product: int, quantity: int) -> int:
    try:
        return place(product, quantity)
    except Exception:
        return -1


if __name__ == "__main__":
    print("commande", attempt(1, 12), label(12))
    print("refus", attempt(2, 1))
    print("stock restant", attempt(1, 14))
    print("total", total([0, 2], [1, 3]))
