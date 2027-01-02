#!/usr/bin/env python3
"""Vendor CPython's standard library into stdlib/.

    python3 tools/vendor_stdlib.py /path/to/cpython

Copies the tracked files of `Lib/` at the tag below from a CPython git
checkout, unmodified, replacing what stdlib/ held. The files come from
`git archive`, so the checkout's working tree and its `__pycache__`
directories do not matter. Refresh the SSL verification key list from
the same tag so the native binding uses the bundled library's policy.

    python3.12 tools/vendor_stdlib.py --compile

Compiles stdlib/ with the running CPython 3.12 into `__pycache__`
directories, which git ignores, to speed up repeated imports in the
differential test suite (bpython also compiles `.py` directly when no
`.pyc` is present). Files that do not compile (the test suite keeps some
on purpose) are skipped.
"""

import argparse
import compileall
import io
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

TAG = "v3.12.16"
ROOT = Path(__file__).resolve().parent.parent
STDLIB = ROOT / "stdlib"


def vendor(checkout):
    data = subprocess.run(
        ["git", "-C", str(checkout), "archive", "--format=tar", TAG, "Lib"],
        check=True, capture_output=True).stdout
    keys = subprocess.check_output(
        ["git", "-C", str(checkout), "show",
         f"{TAG}:Modules/_ssl/distrusted_spki.h"])
    if STDLIB.exists():
        shutil.rmtree(STDLIB)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        members = [m for m in tar.getmembers() if m.name.startswith("Lib/")]
        for m in members:
            m.name = m.name[len("Lib/"):]
        tar.extractall(STDLIB, members=members, filter="data")
    (ROOT / "src/ffi/distrusted_spki.h").write_bytes(keys)
    count = sum(1 for p in STDLIB.rglob("*") if p.is_file())
    print(f"stdlib/: {count} files from {TAG}")


def compile_all():
    if sys.version_info[:2] != (3, 12):
        sys.exit("run --compile with python3.12")
    ok = compileall.compile_dir(str(STDLIB), quiet=2, workers=0)
    print("stdlib/ compiled" + ("" if ok else ", some files skipped"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("checkout", nargs="?", type=Path,
                    help="a CPython git checkout that has the tag " + TAG)
    ap.add_argument("--compile", action="store_true",
                    help="compile stdlib/ for bpython to load")
    args = ap.parse_args()
    if args.checkout is None and not args.compile:
        ap.error("give a CPython checkout, --compile, or both")
    if args.checkout is not None:
        vendor(args.checkout)
    if args.compile:
        compile_all()


if __name__ == "__main__":
    main()
