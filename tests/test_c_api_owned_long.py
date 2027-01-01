"""A C extension can own an integer independently of a Python binding."""
import ctypes as c
import sys

make = c.pythonapi.PyLong_FromLong
make.restype = c.c_void_p
raw = c.c_void_p(make(98172488))
value = c.cast(raw.value, c.py_object).value
before = sys.getrefcount(value)
c.pythonapi.Py_DecRef(raw)
after = sys.getrefcount(value)
print(value, before - after)
