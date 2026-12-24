#!/usr/bin/env python3.12
"""Check the float and complex test tables against CPython.

The tests in src/pyo/float*_tests.blood and complexobj_tests.blood hold
tables of pairs: a Python expression in the prefix form that
floatexpr_tests.blood describes, and what python3.12 shows for it. This
runs every expression on the Python that executes this script and
reports each pair whose expectation differs, so an expected value or an
error message in those tables is never a guess.

    python3.12 tools/check_float_cases.py
    python3.12 tools/check_float_cases.py --expect < expressions

With --expect it reads one expression a line and prints each as a table
row with CPython's answer, ready to paste into a test.
"""

import operator
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class F(float):
    """The float subclass the test evaluator calls `F`."""


class C(complex):
    """The complex subclass the test evaluator calls `C`."""


ATOMS = {
    "inf": float("inf"), "nan": float("nan"), "float": float,
    "complex": complex, "int": int, "str": str, "F": F, "C": C,
}

BINARY = {
    "+": operator.add, "-": operator.sub, "*": operator.mul,
    "/": operator.truediv, "//": operator.floordiv, "%": operator.mod,
    "**": operator.pow, "divmod": divmod, "<": operator.lt,
    "<=": operator.le, "==": operator.eq, "!=": operator.ne,
    ">": operator.gt, ">=": operator.ge,
    "samehash": lambda a, b: hash(a) == hash(b),
}

UNARY = {
    "neg": operator.neg, "pos": operator.pos, "abs": abs, "bool": bool,
    "hash": hash, "repr": repr, "tyname": lambda x: type(x).__name__,
}

TOKEN = re.compile(r"\s*(b?'[^']*'|[()]|[^\s()]+)")


def tokens(text):
    pos = 0
    out = []
    while pos < len(text.rstrip()):
        m = TOKEN.match(text, pos)
        out.append(m[1])
        pos = m.end()
    return out


def apply(op, args):
    if op[0] == ".":
        return getattr(args[0], op[1:])(*args[1:])
    if op[0] == "@":
        return getattr(args[0], op[1:])
    if callable(ATOMS.get(op)):
        return ATOMS[op](*args)
    if op == "pow":
        return pow(*args)
    if len(args) == 1:
        return UNARY[op](args[0])
    return BINARY[op](args[0], args[1])


def evaluate(toks):
    """The value of the expression at the front of `toks`, which it
    consumes."""
    tok = toks.pop(0)
    if tok != "(":
        # The atoms are this repository's own test source.
        return eval(tok, dict(ATOMS))
    op = toks.pop(0)
    args = []
    while toks[0] != ")":
        args.append(evaluate(toks))
    toks.pop(0)
    return apply(op, args)


def run(expr):
    try:
        return repr(evaluate(tokens(expr)))
    except Exception as e:
        return f"{type(e).__name__}: {e}"


TABLE = re.compile(r"let cases: Vec<str> = \[(.*?)\n\s*\]\n", re.S)
STRING = re.compile(r'r"([^"]*)"|"((?:[^"\\]|\\.)*)"', re.S)
ESCAPES = {"n": "\n", "t": "\t"}


def plain(text):
    """The value of an ordinary Blood string literal's body."""
    text = text.replace("$$", "$")
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m[1], m[1]), text)


def cases(source):
    """The (expression, expectation) pairs of every table in a file."""
    for table in TABLE.finditer(source):
        whole = []
        for m in STRING.finditer(table[1]):
            raw, ordinary = m.groups()
            whole.append(raw if raw is not None else plain(ordinary))
        if len(whole) % 2:
            sys.exit("a case table has an odd number of strings")
        yield from zip(whole[::2], whole[1::2])


def literal(text):
    """A Blood string literal for `text`."""
    if '"' not in text and "\\" in text:
        return f'r"{text}"'
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + text.replace("$", "$$") + '"'


def expect():
    for line in sys.stdin:
        expr = line.strip()
        if not expr or expr.startswith("#"):
            continue
        row = f"            {literal(expr)}, {literal(run(expr))},"
        if len(row) > 79:
            row = (f"            {literal(expr)},\n"
                   f"                {literal(run(expr))},")
        print(row)


def test_files():
    pyo = ROOT / "src" / "pyo"
    return sorted(pyo.glob("float*_tests.blood")) + [
        pyo / "complexobj_tests.blood"]


def main():
    if sys.version_info[:2] != (3, 12):
        sys.exit("check_float_cases.py: run with python3.12")
    if sys.argv[1:] == ["--expect"]:
        expect()
        return 0
    total = bad = 0
    for path in test_files():
        if not path.exists():
            continue
        for expr, want in cases(path.read_text()):
            total += 1
            got = run(expr)
            if got != want:
                bad += 1
                print(f"{path.name}: {expr}\n    python3.12 {got}\n"
                      f"    the table  {want}")
    print(f"check_float_cases.py: {total} cases, {bad} differ from "
          "python3.12")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
