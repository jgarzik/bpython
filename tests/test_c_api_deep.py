"""Exposing a deeply nested tuple must not consume the native stack."""
import ctypes as c

kind = c.pythonapi.PyObject_Type
kind.argtypes = c.py_object,
kind.restype = c.py_object
value = 42
for _ in range(100000):
    value = (value, (1,))
print(kind(value) is tuple)
value = []
for _ in range(50000):
    value = [(value,)]
print(kind(value) is list)
