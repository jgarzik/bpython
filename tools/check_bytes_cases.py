#!/usr/bin/env python3.12
"""Check the bytes and bytearray test tables against CPython.

The tests in src/pyo/bytes*_tests.blood and bytearray*_tests.blood hold
tables of pairs: a line of Python and what python3.12 shows for it (see
bytesexpr_tests.blood). This runs every line on the Python that executes
this script and reports each pair whose expectation differs, so an
expected value or an error message in those tables is never a guess.

    python3.12 tools/check_bytes_cases.py
"""

import ast
import sys
from pathlib import Path

from check_str_cases import cases

ROOT = Path(__file__).resolve().parent.parent


class B(bytes):
    """The bytes subclass the test evaluator calls `B`."""


class BA(bytearray):
    """The bytearray subclass the test evaluator calls `BA`."""


def getslice(x, i, j, k):
    return x[i:j:k]


def setslice(x, i, j, k, v):
    x[i:j:k] = v


def delslice(x, i, j, k):
    del x[i:j:k]


NAMES = {
    "B": B,
    "BA": BA,
    "HUGE": 2 ** 70,
    "tyname": lambda x: type(x).__name__,
    "getslice": getslice,
    "setslice": setslice,
    "delslice": delslice,
}
PLAIN = (bool, int, str, bytes, bytearray)


def show(v):
    """What the test evaluator's `bx_show` prints for a value."""
    if type(v) is list:
        return "[" + ", ".join(show(x) for x in v) + "]"
    if type(v) is tuple:
        inner = ", ".join(show(x) for x in v)
        return f"({inner},)" if len(v) == 1 else f"({inner})"
    if v is None or v is NotImplemented or isinstance(v, PLAIN):
        return repr(v)
    return f"<{type(v).__name__}>"


def run(line):
    # The lines are this repository's own test source.
    scope = dict(NAMES)
    body = ast.parse(line).body
    last = body.pop() if isinstance(body[-1], ast.Expr) else None
    try:
        exec(compile(ast.Module(body, []), "<case>", "exec"), scope)
        if last is None:
            return "None"
        return show(eval(compile(ast.Expression(last.value), "<case>",
                                 "eval"), scope))
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def tables():
    src = ROOT / "src/pyo"
    return sorted([*src.glob("bytes*_tests.blood"),
                   *src.glob("bytearray*_tests.blood")])


def main():
    if sys.version_info[:2] != (3, 12):
        sys.exit("check_bytes_cases.py: run with python3.12")
    total = bad = 0
    for path in tables():
        for line, want in cases(path.read_text()):
            total += 1
            got = run(line)
            if got != want:
                bad += 1
                print(f"{path.name}: {line}\n    python3.12 {got}\n"
                      f"    the table  {want}")
    print(f"check_bytes_cases.py: {total} cases, {bad} differ from python3.12")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
