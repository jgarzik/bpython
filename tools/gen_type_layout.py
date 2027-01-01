#!/usr/bin/env python3
"""Write tools/type_layout.txt: what CPython 3.12 says about the structs of
the types in tools/types.txt.

Run it with CPython 3.12 on x86-64 Linux after adding a type:

    python3.12 -S tools/gen_type_layout.py
"""

import importlib
import sys
import sysconfig
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VALID_VERSION_TAG = 1 << 19     # comes and goes with the method cache

# Modules that make types only when something uses them.
PACKAGES = ("asyncio collections ctypes curses.panel datetime dbm.gnu "
            "dbm.ndbm decimal functools io itertools re socket sqlite3 ssl "
            "typing xml.etree.ElementTree zoneinfo").split()

# The names that CPython has for some of our types. It is built without nis,
# whose exception is made like that of zlib.
OTHER_NAMES = {
    "_managedbuffer": "managedbuffer",
    "nis.error": "zlib.error",
    "SignalDict": "abc.SignalDict",
    "symtable_entry": "symtable entry",
}

HEADER = """\
# The structs of the static types in CPython 3.12, by tools/gen_type_layout.py:
# CONST basicsize itemsize dictoffset weakrefoffset flags
# A type that is not here has those of its base.
"""


def import_everything():
    extensions = Path(sysconfig.get_path("platstdlib"), "lib-dynload")
    names = {p.name.split(".")[0] for p in extensions.iterdir()}
    for name in sorted({*sys.builtin_module_names, *names, *PACKAGES}):
        if "test" in name:
            continue
        try:
            importlib.import_module(name)
        except ImportError:
            print(f"cannot import {name}", file=sys.stderr)


def native_types():
    """The types by qualified name. A class in Python that replaces a type of
    the same name in C comes last."""
    found = {}
    pending, seen = [object], {object}
    while pending:
        cls = pending.pop()
        prefix = "" if cls.__module__ == "builtins" else cls.__module__ + "."
        same = found.setdefault(prefix + cls.__qualname__, [])
        in_python = "__dict__" in vars(cls)
        same.insert(len(same) if in_python else 0, cls)
        for sub in type.__subclasses__(cls):
            if sub not in seen:
                seen.add(sub)
                pending.append(sub)
    return found


def main():
    warnings.simplefilter("ignore")
    import_everything()
    found = native_types()
    rows = []
    for line in (ROOT / "tools/types.txt").read_text().splitlines():
        words = line.split("#")[0].split()
        if not words:
            continue
        const, name, _ = words
        name = OTHER_NAMES.get(name, name)
        if name not in found:
            print(f"CPython has no {name}", file=sys.stderr)
            continue
        cls = found[name][0]
        rows.append(f"{const} {cls.__basicsize__} {cls.__itemsize__} "
                    f"{cls.__dictoffset__} {cls.__weakrefoffset__} "
                    f"{cls.__flags__ & ~VALID_VERSION_TAG:#x}\n")
    (ROOT / "tools/type_layout.txt").write_text(HEADER + "".join(rows))


if __name__ == "__main__":
    main()
