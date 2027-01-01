"""Check compiler growth on independent scopes, names and handlers.

Run with ./bpython tools/check_compile_scaling.py on an idle host.
A fourfold increase should stay well below quadratic growth (16x).
"""

from statistics import median
from time import perf_counter


def elapsed(source):
    start = perf_counter()
    compile(source, "<scaling>", "exec")
    return perf_counter() - start


def measure(pattern, size):
    source = "".join(pattern.format(i) for i in range(size))
    return median(elapsed(source) for _ in range(3))


def main():
    cases = {
        "scopes": "def f{}(): pass\n",
        "names": "x{} = None\n",
        "handlers": "try: f()\nexcept: pass\n",
    }
    failures = []
    for name, pattern in cases.items():
        small = measure(pattern, 2000)
        large = measure(pattern, 8000)
        ratio = large / small
        print(f"{name}: {small:.4f}s -> {large:.4f}s ({ratio:.1f}x)")
        if ratio > 9:
            failures.append(name)
    if failures:
        raise SystemExit("Excessive compiler growth in " + ", ".join(failures))


if __name__ == "__main__":
    main()
