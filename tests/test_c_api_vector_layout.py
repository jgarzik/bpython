"""Native readers must never interpret a reference count as a function."""
from ctypes import c_void_p, c_ulong, py_object, pythonapi

touch = pythonapi.PyObject_Type
touch.argtypes = py_object,
touch.restype = py_object
for f in (lambda: None, list, len, str.join, [].append):
    tp = touch(f)
    flags = c_ulong.from_address(id(tp) + 168).value
    offset = c_ulong.from_address(id(tp) + 56).value
    print(not flags & (1 << 11) or offset >= 16)
