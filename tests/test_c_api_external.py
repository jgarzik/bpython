"""Objects with storage outside the interpreter heap retain their identity."""
from ctypes import (Structure, byref, c_char_p, c_int, c_void_p, py_object,
                    pythonapi, addressof)


class Slot(Structure):
    _fields_ = [("slot", c_int), ("function", c_void_p)]


class Spec(Structure):
    _fields_ = [("name", c_char_p), ("size", c_int), ("itemsize", c_int),
                ("flags", c_int), ("slots", c_void_p)]


slots = (Slot * 1)()
spec = Spec(b"native.External", 24, 0, 0, addressof(slots))
new_type = pythonapi.PyType_FromSpec
new_type.argtypes = c_void_p,
new_type.restype = py_object
tp = new_type(byref(spec))
init = pythonapi.PyObject_Init
init.argtypes = c_void_p, py_object
init.restype = c_void_p
get = pythonapi.PyObject_Type
get.argtypes = c_void_p,
get.restype = py_object
append = pythonapi.PyList_Append
append.argtypes = py_object, c_void_p
append.restype = c_int
block = (c_void_p * 3)(0, 0, 195)
addr = init(block, tp)
print(addr == addressof(block), get(addr) is tp)
values = []
for _ in range(50):
    append(values, addr)
print(len(values), all(x is values[0] for x in values))
print(type(values[0]) is tp, id(values[0]) == addr, block[2])
values.clear()
print(get(addr) is tp, block[2])

# Hand the sole C reference to the list, then release that last owner.
alloc = pythonapi.PyObject_Malloc
alloc.argtypes = c_void_p,
alloc.restype = c_void_p
drop = pythonapi.Py_DecRef
drop.argtypes = c_void_p,
drop.restype = None
import sys
before = sys.getrefcount(tp)
for _ in range(80):
    addr = init(alloc(24), tp)
    append(values, addr)
    drop(addr)
    assert id(values[0]) == addr
    assert get(addr) is tp
    values.clear()
print("released")
print(sys.getrefcount(tp) == before)
