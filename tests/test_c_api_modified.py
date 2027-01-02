"""A C metaclass can replace an inherited tp_new during initialization."""
import ctypes as c

ptr = c.c_void_p
obj = c.py_object


class Spec(c.Structure):
    _fields_ = [("name", c.c_char_p), ("size", c.c_int), ("itemsize", c.c_int),
                ("flags", c.c_int), ("slots", ptr)]


slots = (ptr * 2)()
spec = Spec(b"native.Test", 24, 0, 0, c.addressof(slots))
factory = c.pythonapi.PyType_FromSpec
factory.argtypes = ptr,
factory.restype = obj
tp = factory(c.byref(spec))
modified = c.pythonapi.PyType_Modified
modified.argtypes = obj,
modified.restype = None
new = ptr.from_address(id(tp) + 312)
old = new.value
hook = c.PYFUNCTYPE(obj, ptr, ptr, ptr)(lambda *args: "constructed")
try:
    new.value = c.cast(hook, ptr).value
    modified(tp)
    print(tp() == "constructed")
finally:
    new.value = old
    modified(tp)
print(type(tp()) is tp)
