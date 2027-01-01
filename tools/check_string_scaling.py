"""Check that local string growth avoids repeated full-prefix copies."""

from statistics import median
from time import perf_counter


def append(count):
    result = ""
    for _ in range(count):
        result += "x"
    return result


def elapsed(count):
    start = perf_counter()
    result = append(count)
    duration = perf_counter() - start
    assert result == "x" * count
    return duration


def main():
    small, large = [
        median(elapsed(n) for _ in range(5)) for n in (20000, 80000)
    ]
    ratio = large / small
    print(f"append: {small:.4f}s -> {large:.4f}s ({ratio:.1f}x)")
    if ratio > 9:
        raise SystemExit("Excessive local string growth")


if __name__ == "__main__":
    main()
