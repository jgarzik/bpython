"""C variadic formatting, object conversions and warning filters."""
import ctypes as ct
from pathlib import Path
import subprocess
import tempfile
import warnings


# Publish the interpreter's extension API before loading the fixture.
ct.pythonapi.PyUnicode_FromFormat

with tempfile.TemporaryDirectory() as tmp:
    src = Path(__file__).parent / "capi" / "format.c"
    lib = str(Path(tmp) / "format.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-o", lib, str(src)], check=True)
    api = ct.PyDLL(lib)

for name in ("integers", "fields", "problem", "invalid"):
    getattr(api, name).restype = ct.py_object
api.fields.argtypes = api.problem.argtypes = ct.py_object, ct.py_object
api.notices.argtypes = ct.py_object,
api.invalid.argtypes = ct.c_int,

api.precision.restype = ct.py_object
api.precision.argtypes = ct.py_object,
print(repr(api.precision("🦄z")))
print(api.integers())
print(api.fields("café", [1, 2]))
for i in range(4):
    try:
        api.invalid(i)
    except Exception as exc:
        print(type(exc).__name__, str(exc))
try:
    api.problem(ValueError, ["é"])
except ValueError as exc:
    print(exc)


class Broken:
    def __repr__(self):
        raise RuntimeError("repr failed")


try:
    api.problem(ValueError, Broken())
except RuntimeError as exc:
    print(exc)

with warnings.catch_warnings(record=True) as found:
    warnings.simplefilter("always")
    print(api.notices(DeprecationWarning))
    print([(w.category.__name__, str(w.message)) for w in found])
    warnings.simplefilter("error", RuntimeWarning)
    try:
        api.notices(RuntimeWarning)
    except RuntimeWarning as exc:
        print(exc)
