"""Native readers must never interpret a reference count as a function."""
from ctypes import (POINTER, PYFUNCTYPE, c_char_p, c_void_p, c_ulong,
                    py_object, pythonapi)

touch = pythonapi.PyObject_Type
touch.argtypes = py_object,
touch.restype = py_object
for f in (lambda: None, list, len, str.join, [].append):
    tp = touch(f)
    flags = c_ulong.from_address(id(tp) + 168).value
    offset = c_ulong.from_address(id(tp) + 56).value
    print(not flags & (1 << 11) or offset >= 16)

touch(len)
definition = c_void_p.from_address(id(len) + 16).value
print(bool(definition))
if definition:
    print(c_char_p.from_address(definition).value)
    vector = c_void_p.from_address(id(len) + 48).value
    call = PYFUNCTYPE(py_object, py_object, POINTER(py_object), c_ulong,
                      c_void_p)(vector)
    print(call(len, (py_object * 1)([1, 2]), 1, None))


class Example:
    def method(self):
        pass


bound = Example().method
touch(bound)
print(c_void_p.from_address(id(bound) + 16).value == id(bound.__func__))
print(c_void_p.from_address(id(bound) + 24).value == id(bound.__self__))
