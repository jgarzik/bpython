"""Transfer of exception state between C and the interpreter."""
import ctypes as ct
from pathlib import Path
import subprocess
import sys
import tempfile


def api(name, result, *args):
    f = ct.pythonapi[name]
    f.restype = result
    f.argtypes = args
    return f


obj = ct.py_object
get = api("PyErr_GetRaisedException", ct.c_void_p)
print(get())
with tempfile.TemporaryDirectory() as tmp:
    src = Path(__file__).parent / "capi" / "raised.c"
    lib = str(Path(tmp) / "raised.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-o", lib, str(src)], check=True)
    check = ct.PyDLL(lib).roundtrip
    check.argtypes = obj,
    print(check(RuntimeError("raised")))
    normalize = ct.PyDLL(lib).normalize
    normalize.argtypes = obj, obj
    normalize.restype = obj
    error = LookupError("original")
    print(normalize(Exception, error) is error)
    print(normalize(RuntimeError, ("one", "two")).args)

    class Broken(Exception):
        def __init__(self):
            raise ValueError("broken")

    print(repr(normalize(Broken, None)))

handled = api("PyErr_GetHandledException", obj)
set_handled = api("PyErr_SetHandledException", None, ct.c_void_p)
set_tb = api("PyException_SetTraceback", ct.c_int, obj, obj)
keep = api("Py_IncRef", None, obj)
other = ValueError()
try:
    raise RuntimeError
except RuntimeError as exc:
    print(handled() is exc)
    set_handled(id(other))
    print(sys.exception() is other)
    set_handled(None)
    print(sys.exception())
    set_handled(id(exc))
    print(set_tb(other, exc.__traceback__))
    print(other.__traceback__ is exc.__traceback__)
    print(set_tb(other, None), other.__traceback__)
    for kind in ("Cause", "Context"):
        assign = api("PyException_Set" + kind, None, obj, ct.c_void_p)
        keep(exc)
        assign(other, id(exc))
        attr = "__" + kind.lower() + "__"
        print(getattr(other, attr) is exc, other.__suppress_context__)
        assign(other, None)
        print(getattr(other, attr))
print(sys.exception())

# Cython inspects the active exception when constructing a traceback.
touch = api("PyObject_Type", obj, obj)
try:
    raise KeyError("first")
except KeyError as cause:
    try:
        raise RuntimeError("outer") from cause
    except RuntimeError as exc:
        touch(exc)
        for offset, value in ((24, exc.args), (40, exc.__traceback__),
                              (48, exc.__context__), (56, exc.__cause__)):
            print(ct.c_void_p.from_address(id(exc) + offset).value == id(value))
        print(ct.c_ubyte.from_address(id(exc) + 64).value)
        exc.__traceback__ = None
        touch(exc)
        print(ct.c_void_p.from_address(id(exc) + 40).value is None)
