from geometry import hypotenuse, scaled
from operations import add, countdown_sum, quotient


def main() -> None:
    print("somme", add(2, 3))
    print("quotient", quotient(17, 2, 1))
    print("rebours", countdown_sum(5))
    print("hypotenuse", hypotenuse(3, 4))
    print("echelle", scaled(21))


if __name__ == "__main__":
    main()
