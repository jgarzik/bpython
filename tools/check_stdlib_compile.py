#!/usr/bin/env python3
"""Compile every non-test stdlib .py module with bpython's own source compiler.

Verifies that bpython's parser, symtable, and bytecode compiler accept the full
vendored Python 3.12 standard library without relying on CPython-precompiled
.pyc files.
"""

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BPYTHON = ROOT / "bpython"

PROBE = r"""
import os, sys

root = sys.argv[1]
total = 0
errs = []
for dp, _, fns in os.walk(root):
    if '/test' in dp or dp.endswith('/test') or '__pycache__' in dp:
        continue
    for fn in sorted(fns):
        if not fn.endswith('.py'):
            continue
        path = os.path.join(dp, fn)
        total += 1
        try:
            with open(path, 'rb') as f:
                src = f.read()
            compile(src, path, 'exec')
        except BaseException as exc:
            errs.append((path, type(exc).__name__, str(exc)))

if errs:
    for path, etype, msg in errs[:20]:
        print(f"FAIL {path}: {etype}: {msg}", file=sys.stderr)
    print(f"stdlib compile failed: {len(errs)}/{total} errors", file=sys.stderr)
    sys.exit(1)

print(f"check_stdlib_compile.py: compiled {total}/{total} stdlib files")
"""


def main():
    if not BPYTHON.exists():
        sys.exit(f"missing {BPYTHON}; build bpython first")
    proc = subprocess.run(
        [str(BPYTHON), "-B", "-c", PROBE, str(ROOT / "stdlib")],
        cwd=str(ROOT),
    )
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
