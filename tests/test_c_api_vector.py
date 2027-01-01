"""A native callable using PyVectorcall_Call for tp_call."""
import ctypes as c
from pathlib import Path
import subprocess
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    lib = str(Path(tmp) / "vector.so")
    src = Path(__file__).parent / "capi" / "vector.c"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                    "-o", lib, str(src)], check=True)
    dll = c.PyDLL(lib)
    dll.make_type.restype = c.py_object
    dll.configure.argtypes = c.py_object,
    dll.configure.restype = None
    call = dll.make_type()()
    dll.configure(call)
    print(call() is call, call(2345), call(1, abc=2))

    dll.make_fallback.restype = c.py_object
    optional = dll.make_fallback()()
    print(optional(1, 2))
    dll.configure(optional)
    print(optional(1, 2))

    dll.configure_swap.argtypes = c.py_object,
    dll.configure_swap.restype = None
    dll.configure_swap(call)
    values = [[], 1234]
    call(values)
    print(values)
    call(values)
    print(values)
