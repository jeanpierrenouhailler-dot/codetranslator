from stats import deviation


def stable(a: float, b: float) -> bool:
    return deviation(a, b) < 1


if __name__ == "__main__":
    print(stable(1.0, 2.0) and not stable(1.0, 9.0))
