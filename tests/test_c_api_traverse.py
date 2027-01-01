"""A scalar with multiple bases must have storage for its built-in value."""
import ctypes as ct
import gc
from pathlib import Path
import subprocess
import tempfile


ct.pythonapi.PyType_Ready
with tempfile.TemporaryDirectory() as tmp:
    src = Path(__file__).parent / "capi" / "traverse.c"
    lib = str(Path(tmp) / "traverse.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-o", lib, str(src)], check=True)
    probe = ct.PyDLL(lib)
    probe.scalar_type.restype = ct.py_object
    Scalar = probe.scalar_type()

print(Scalar.__base__.__name__, issubclass(Scalar, float))
value = Scalar(2.5)
print(float(value), value == 2.5)
# Request a native pointer before inspecting the scalar payload.
kind = ct.pythonapi.PyObject_Type
kind.argtypes = ct.py_object,
kind.restype = ct.py_object
assert kind(value) is Scalar
print(ct.c_double.from_address(id(value) + 16).value)
gc.collect()
print(float(value))

# The wrapper around extension-owned memory retains its original capacity
# even if the extension subsequently requests more space for new instances.
alloc = ct.pythonapi.PyObject_Malloc
alloc.argtypes = ct.c_size_t,
alloc.restype = ct.c_void_p
init = ct.pythonapi.PyObject_Init
init.argtypes = ct.c_void_p, ct.py_object
init.restype = ct.py_object
address = alloc(64)
external = init(address, Scalar.__base__)
print(id(external) == address)
probe.grow_base.restype = None
probe.grow_base()
print(id(external) == address)
