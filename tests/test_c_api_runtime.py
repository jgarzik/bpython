"""Native object headers and runtime protocol entry points."""
import builtins
import ctypes as c
import sys


def api(name, result, *args):
    fn = c.pythonapi[name]
    fn.argtypes = args
    fn.restype = result
    return fn


ptr = c.c_void_p
obj = c.py_object
init = api("PyObject_Init", ptr, ptr, obj)
block = (ptr * 3)(0, 0, 42)
print(init(block, object) == c.addressof(block), list(block) == [1, id(object), 42])
try:
    init(None, object)
except MemoryError:
    print("allocation failure")

print(api("PyEval_GetBuiltins", ptr)() == id(vars(builtins)))
get = api("PySys_GetObject", ptr, c.c_char_p)
print(get(b"path") == id(sys.path), get(b"nonexistent_attribute"))
api("PyType_Modified", None, obj)(object)
print(api("PyErr_CheckSignals", c.c_int)())


class Sample:
    def __bytes__(self):
        return b"custom"

    def fileno(self):
        return 13


for name, result, cases in (
        ("PyObject_AsFileDescriptor", c.c_int, (Sample(), 11, -2, [])),
        ("PyObject_Bytes", obj, (Sample(), b"data", [65, 66], 4, "a"))):
    fn = api(name, result, obj)
    for value in cases:
        try:
            print(fn(value))
        except Exception as exc:
            print(type(exc).__name__)

for name, args in (("PyErr_NoMemory", ()), ("PyErr_SetFromErrno", (OSError,))):
    try:
        api(name, ptr, *([obj] * len(args)))(*args)
    except Exception as exc:
        print(isinstance(exc, args[0] if args else MemoryError))


def reports():
    from pathlib import Path
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        lib = str(Path(tmp) / "runtime.so")
        src = Path(__file__).parent / "capi" / "runtime.c"
        subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Werror",
                        "-o", lib, str(src)], check=True)
        dll = c.PyDLL(lib)
        dll.report.argtypes = obj, obj
        dll.report.restype = None
        dll.missing.argtypes = obj,
        dll.missing.restype = dll.bad.restype = None
        old = sys.unraisablehook, sys.excepthook
        try:
            sys.unraisablehook = lambda u: print(u.exc_value, u.object)
            sys.excepthook = lambda t, v, tb: print(t.__name__, v)
            dll.report(ValueError, "owner")
            print(sys.last_exc)
        finally:
            sys.unraisablehook, sys.excepthook = old
        try:
            dll.bad()
        except SystemError as exc:
            print(exc)
        try:
            dll.missing(OSError)
        except FileNotFoundError as exc:
            print(exc.errno)


reports()
