"""Native variadic argument parsing, value construction and calls."""
import ctypes as ct
from pathlib import Path
import subprocess
import tempfile

# Publish the interpreter's C API before loading the native consumer.
ct.pythonapi.Py_IncRef
with tempfile.TemporaryDirectory() as tmp:
    src = Path(__file__).parent / "capi" / "varargs.c"
    lib = str(Path(tmp) / "varargs.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-o", lib, str(src)], check=True)
    dll = ct.PyDLL(lib)


def run(name, *args):
    fn = dll[name]
    fn.argtypes = [ct.py_object] * len(args)
    fn.restype = ct.py_object
    try:
        print(fn(*args))
    except (TypeError, ValueError) as exc:
        print(type(exc).__name__, str(exc))


run("parse_kw", ("a\0𝄞",), {"truth": [1], "obj": "hello"})
run("parse_kw", (), {"text": b"xy", "x": -12})
run("parse_kw", ("abc", 1, 3), {})
run("parse_kw", ("abc",), {"other": 1})
run("parse_pair", (), {"a": 2})
run("parse_pair", (3,), {"b": 2.75})
run("parse_pair", (), {})
run("parse_pair", (1,), {"a": 2})
run("parse_nested", ((1, 2), "a"), str)
run("parse_nested", ((1, 2), "a"), int)
run("parse_nested", (), str)
run("call_pair", lambda *x: x, (1, 2))
run("call_fmt", lambda *x: x)
run("call_method", "aXbcX")


class Index:
    def __index__(self):
        return 5


parse = ct.pythonapi._PyArg_ParseTuple_SizeT
parse.argtypes = ct.py_object, ct.c_char_p
for v in (2**100, -2**100, Index(), 3.5, -1):
    for fmt in (b"n", b"k", b"K", b"I", b"L"):
        try:
            out = ct.c_uint() if fmt == b"I" else ct.c_ssize_t()
            print(fmt, parse((v,), fmt, ct.byref(out)), out.value)
        except (OverflowError, TypeError) as exc:
            print(fmt, type(exc).__name__, str(exc))
