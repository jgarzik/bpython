"""Numeric conversion widths, sign extension and overflow reporting."""
from ctypes import (Structure, addressof, byref, c_double, c_int, c_long,
                    c_ulong, c_void_p, py_object, pythonapi)
from types import (BuiltinFunctionType, GetSetDescriptorType, MappingProxyType,
                   MemberDescriptorType, MethodDescriptorType)


def api(name, result, *args):
    f = pythonapi[name if name.startswith("_") else "Py" + name]
    f.restype = result
    f.argtypes = args
    return f


class Index:
    def __index__(self):
        return 42


def show(f, *args):
    try:
        print(f(*args))
    except Exception as exc:
        print(type(exc).__name__, exc)


values = (0, -1, 2**63 - 1, -(2**63), 2**63, 2**64 - 1, 2**64, -2**75)
for name in ("Long", "LongLong"):
    convert = api("Long_As" + name + "AndOverflow", c_long, py_object,
                  c_void_p)
    for value in (*values, Index(), None):
        overflow = c_int(42)
        show(convert, value, byref(overflow))
        print("overflow", overflow.value)
for name, result in (("LongLong", c_long), ("Ssize_t", c_long),
                     ("UnsignedLong", c_ulong), ("UnsignedLongLong", c_ulong),
                     ("VoidPtr", c_void_p)):
    convert = api("Long_As" + name, result, py_object)
    for value in (*values, Index(), 1.5):
        show(convert, value)
    if name != "UnsignedLongLong":
        print(api("Long_From" + name, py_object, result)(-1))
for value in values:
    print(api("_PyLong_Sign", c_int, py_object)(value))
for value in (1.25, -2.25, 1e80, float("inf"), float("nan")):
    show(api("Long_FromDouble", py_object, c_double), value)
for value in ("0011", "-123", "0xf0", "x"):
    show(api("Long_FromUnicodeObject", py_object, py_object, c_int), value, 0)
for value in (Index(), 123, 1.25, "1.2", b"2.4", None):
    show(api("Float_AsDouble", c_double, py_object), value)
    show(api("Float_FromString", py_object, py_object), value)



class Pair(Structure):
    _fields_ = [("real", c_double), ("imag", c_double)]


class Complex:
    def __complex__(self):
        return 2 - 3j


z = api("Complex_FromDoubles", py_object, c_double, c_double)(4, -0.5)
print(z)
for value in (z, 42, Complex(), Index()):
    show(api("Complex_RealAsDouble", c_double, py_object), value)
    show(api("Complex_ImagAsDouble", c_double, py_object), value)
    pair = api("Complex_AsCComplex", Pair, py_object)(value)
    print(pair.real, pair.imag)
for name, cls in (("CFunction", BuiltinFunctionType), ("Complex", complex),
                  ("FrozenSet", frozenset), ("DictProxy", MappingProxyType),
                  ("GetSetDescr", GetSetDescriptorType),
                  ("MemberDescr", MemberDescriptorType),
                  ("MethodDescr", MethodDescriptorType),
                  ("MemoryView", memoryview)):
    print(name, addressof(c_long.in_dll(pythonapi, "Py" + name + "_Type"))
          == id(cls))
