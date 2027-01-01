"""Cython's protocol, numeric and dictionary operations."""
import ctypes as c
import sys
import types


def api(name, result, *args):
    f = c.pythonapi[name]
    f.argtypes = args
    f.restype = result
    return f


obj = c.py_object
ptr = c.c_void_p
n = c.c_ssize_t
for name, tp in (("PyByteArray_Type", bytearray), ("PyRange_Type", range),
                 ("PyMethod_Type", types.MethodType),
                 ("PyTraceBack_Type", types.TracebackType)):
    print(c.addressof(c.c_byte.in_dll(c.pythonapi, name)) == id(tp))
print(c.c_ulong.in_dll(c.pythonapi, "Py_Version").value == sys.hexversion)
for name in ("Add", "Multiply", "Subtract", "FloorDivide", "TrueDivide",
             "Rshift"):
    print(api("PyNumber_InPlace" + name, obj, obj, obj)(12, 2))


class Matrix:
    def __matmul__(self, x):
        return 123


print(api("PyNumber_MatrixMultiply", obj, obj, obj)(Matrix(), None))
print(api("PyLong_AsUnsignedLongLongMask", c.c_ulonglong, obj)(-1))
print(api("PyLong_AsDouble", c.c_double, obj)(2**76))
print(api("PyLong_FromSize_t", obj, c.c_size_t)(2**64 - 1))
print(api("_PyLong_Copy", obj, obj)(2**99))
parse = api("PyLong_FromString", obj, c.c_char_p, c.POINTER(c.c_char_p), c.c_int)
end = c.c_char_p()
print(parse(b"0xff", c.byref(end), 0), end.value)
data = api("PySequence_List", obj, obj)(range(5))
print(api("PyList_SetSlice", c.c_int, obj, n, n, obj)(data, 1, 4, [8]), data)
d = api("_PyDict_NewPresized", obj, n)(32)
item = object()
print(api("PyDict_SetDefault", ptr, obj, obj, obj)(d, "a", item) == id(item))
print(api("PyDict_Update", c.c_int, obj, obj)(d, {"b": 4}), d["b"])
put = api("_PyDict_SetItem_KnownHash", c.c_int, obj, obj, obj, n)
get = api("_PyDict_GetItem_KnownHash", ptr, obj, obj, n)
print(put(d, "c", item, hash("c")), get(d, "c", hash("c")) == id(item))
