"""Metadata that compiled extensions read for global lookups."""
import ctypes as c

obj = c.py_object
touch = c.pythonapi.PyObject_Type
touch.argtypes = obj,
touch.restype = obj
put = c.pythonapi.PyDict_SetItem
put.argtypes = obj, obj, obj
put.restype = c.c_int
d = {}
touch(d)
size = c.c_ssize_t.from_address(id(d) + 16)
version = c.c_uint64.from_address(id(d) + 24)
print(size.value == 0, version.value != 0)
for value in range(3):
    before = version.value
    name = "".join(("some", "_key"))
    put(d, name, value)
    print(size.value, version.value != before)
    print(c.c_ssize_t.from_address(id(name) + 24).value == hash(name))
