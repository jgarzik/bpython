"""Views of ctypes instances, whose formats only the struct module reads."""
import array
import ctypes


def view(ctype, *values):
    return memoryview((ctype * len(values))(*values))


little = view(ctypes.c_int.__ctype_le__, 1, 2, 3)
big = view(ctypes.c_int.__ctype_be__, 1, 2, 3)
print(little.format, big.format)
print(little == big, big == big, little == view(ctypes.c_int, 1, 2, 4))
print(little == memoryview(array.array("i", [1, 2, 3])))
print(memoryview(array.array("d", [1.0, 2.0, 3.0])) == big)
print(view(ctypes.c_double, float("nan")) == view(ctypes.c_double, 1.0))


class Pair(ctypes.Structure):
    _fields_ = [("a", ctypes.c_int), ("b", ctypes.c_int)]


pair = memoryview(Pair(1, 2))
print(pair.format, pair.ndim, pair == pair)

scalar = memoryview(ctypes.c_int(5))
print(scalar.ndim, scalar.shape, scalar[...] is scalar)
for read in (lambda: scalar[()], lambda: scalar[0], scalar.tolist, pair.tolist,
             lambda: iter(little)):
    try:
        print(read())
    except Exception as exc:
        print(type(exc).__name__, exc)
