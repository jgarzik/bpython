#!/usr/bin/env python3.12
"""Check the str test tables against CPython.

The tests in src/pyo/str*_tests.blood hold tables of pairs: a Python
expression and what python3.12 shows for it (see strexpr_tests.blood).
This runs every expression on the Python that executes this script and
reports each pair whose expectation differs, so an expected value or an
error message in those tables is never a guess.

    python3.12 tools/check_str_cases.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class S(str):
    """The str subclass the test evaluator calls `S`."""


NAMES = {
    "S": S,
    "HUGE": 2 ** 70,
    "tyname": lambda x: type(x).__name__,
    "samehash": lambda a, b: hash(a) == hash(b),
}


def show(v):
    """What the test evaluator's `pe_show` prints for a value."""
    if isinstance(v, str):
        text = str.__repr__(v)
        return text if type(v) is str else f"S({text})"
    if type(v) is list:
        return "[" + ", ".join(show(x) for x in v) + "]"
    if type(v) is tuple:
        inner = ", ".join(show(x) for x in v)
        return f"({inner},)" if len(v) == 1 else f"({inner})"
    if type(v) is dict:
        items = (f"{show(k)}: {show(x)}" for k, x in v.items())
        return "{" + ", ".join(items) + "}"
    if v is None or v is NotImplemented or type(v) in (bool, int, bytes):
        return repr(v)
    return f"<{type(v).__name__}>"


def run(expr):
    # The expressions are this repository's own test source.
    try:
        return show(eval(expr, dict(NAMES)))
    except Exception as e:
        return f"{type(e).__name__}: {e}"


TABLE = re.compile(r"let cases: Vec<str> = \[(.*?)\n\s*\]\n", re.S)
STRING = re.compile(r'r#"(.*?)"#|r"([^"]*)"|"((?:[^"\\]|\\.)*)"', re.S)
ESCAPES = {"n": "\n", "t": "\t"}


def plain(text):
    """The value of an ordinary Blood string literal's body."""
    text = text.replace("$$", "$")
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m[1], m[1]), text)


def cases(source):
    """The (expression, expectation) pairs of every table in a file."""
    for table in TABLE.finditer(source):
        whole = []
        open_piece = ""
        for m in STRING.finditer(table[1]):
            raw_hash, raw, ordinary = m.groups()
            if raw_hash is not None:
                piece = raw_hash
            elif raw is not None:
                piece = raw
            else:
                piece = plain(ordinary)
            piece = open_piece + piece
            # A string too long for one line ends in " +" and goes on in
            # the next one.
            if piece.endswith(" +"):
                open_piece = piece[:-2]
            else:
                whole.append(piece)
                open_piece = ""
        if len(whole) % 2:
            sys.exit("a case table has an odd number of strings")
        yield from zip(whole[::2], whole[1::2])


def main():
    if sys.version_info[:2] != (3, 12):
        sys.exit("check_str_cases.py: run with python3.12")
    total = bad = 0
    for path in sorted((ROOT / "src/pyo").glob("str*_tests.blood")):
        for expr, want in cases(path.read_text()):
            total += 1
            got = run(expr)
            if got != want:
                bad += 1
                print(f"{path.name}: {expr}\n    python3.12 {got}\n"
                      f"    the table  {want}")
    print(f"check_str_cases.py: {total} cases, {bad} differ from python3.12")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
