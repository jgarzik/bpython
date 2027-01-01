"""Native list macros must see mutations made in Python callbacks."""
import ctypes as c

kind = c.pythonapi.PyObject_Type
kind.argtypes = c.py_object,
kind.restype = c.py_object
items = [object()]
kind(items)
items.append(object())
print(c.c_ssize_t.from_address(id(items) + 16).value)
items[0] = object()
array = c.c_void_p.from_address(id(items) + 24).value
print(c.c_void_p.from_address(array).value == id(items[0]))
del items[1]
print(c.c_ssize_t.from_address(id(items) + 16).value)
