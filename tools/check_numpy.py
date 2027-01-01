#!/usr/bin/env python3
"""Probe a CPython 3.12 NumPy wheel in the interpreter running this script.

Run with the wheel's site-packages directory on PYTHONPATH. Use --symbols
to list missing Python imports from the core extension on Linux.
"""
import argparse
import ctypes
import importlib.util
from pathlib import Path
import subprocess


def core_extension():
    spec = importlib.util.find_spec("numpy")
    if spec is None or not spec.origin:
        raise SystemExit("Put the NumPy wheel on PYTHONPATH")
    root = Path(spec.origin).parent
    for folder in ("_core", "core"):
        for path in (root / folder).glob("_multiarray_umath*.so"):
            return path
    raise SystemExit("No NumPy multiarray shared object found")


def check_symbols(path):
    output = subprocess.check_output(
        ["nm", "-D", "--undefined-only", "--", str(path)], text=True
    )
    names = {line.split()[-1].split("@")[0]
             for line in output.splitlines() if line.strip()}
    names = {name for name in names if name.startswith(("Py", "_Py"))}
    library = ctypes.CDLL(None)
    missing = sorted(name for name in names if not hasattr(library, name))
    print(f"{path.name}: {len(names) - len(missing)}/{len(names)} resolved")
    for name in missing:
        print("  ", name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", action="store_true")
    args = parser.parse_args()
    path = core_extension() if args.symbols else None
    try:
        import numpy as np
    finally:
        # Loading an extension publishes bpython's API in the dynamic loader.
        if path is not None:
            check_symbols(path)

    print("NumPy", np.__version__)
    a = np.arange(6, dtype=np.int64).reshape(2, 3)
    if (a[:, ::-1] + 2).tolist() != [[4, 3, 2], [7, 6, 5]]:
        raise SystemExit("Unexpected array result")
    if int(a.sum()) != 15:
        raise SystemExit("Unexpected sum")
    print("Array creation, slicing, addition and reduction passed")


if __name__ == "__main__":
    main()
