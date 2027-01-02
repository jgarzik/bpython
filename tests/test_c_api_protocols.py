"""Object, sequence and iterator protocols through the C API."""
from ctypes import (byref, c_char_p, c_int, c_ssize_t, c_void_p, py_object,
                    pythonapi)


def api(name, result, *args):
    f = pythonapi["Py" + name]
    f.restype = result
    f.argtypes = args
    return f


class Items:
    def __getitem__(self, key):
        if key >= 3:
            raise IndexError
        return key * 2

    def __len__(self):
        return 3


value = Items()
for name in ("Sequence_Size", "Object_Size", "Object_Hash"):
    arg = -42 if name == "Object_Hash" else value
    print(name, api(name, c_ssize_t, py_object)(arg))
for name in ("Callable_Check", "Sequence_Check", "Iter_Check", "Object_Not"):
    check = api(name, c_int, py_object)
    print(name, [check(v) for v in (value, iter(value), [], None, list, {})])
for name in ("Object_GetIter", "SeqIter_New", "Sequence_Tuple"):
    print(name, tuple(api(name, py_object, py_object)(value)))
it = iter([1, 2])
print(api("Iter_Next", py_object, py_object)(it))
print(api("Object_LengthHint", c_ssize_t, py_object, c_ssize_t)(it, 8))
print(api("Object_CallNoArgs", py_object, py_object)(list))
print(api("Object_Type", py_object, py_object)(value) is Items)
print(api("Object_Repr", py_object, py_object)("hi"))
print(api("Object_Str", py_object, py_object)("hi"))
print(api("Object_Format", py_object, py_object, py_object)(15, "02x"))
print(api("Object_GetItem", py_object, py_object, py_object)(value, -1))
print(api("Sequence_GetItem", py_object, py_object, c_ssize_t)(value, -1))
fast = api("Sequence_Fast", py_object, py_object, c_char_p)
print(fast(value, b"expected sequence"))
try:
    fast(123, b"expected sequence")
except TypeError as exc:
    print(exc)
for name, a, b in (("Sequence_Contains", value, 2),
                   ("Object_IsInstance", value, Items),
                   ("Object_IsSubclass", Items, object)):
    print(name, api(name, c_int, py_object, py_object)(a, b))
for suffix, result in (("", py_object), ("Bool", c_int)):
    cmp = api("Object_RichCompare" + suffix, result, py_object, py_object,
              c_int)
    print([cmp(1, 2, op) for op in range(6)])
for op in ("Concat", "InPlaceConcat"):
    print(api("Sequence_" + op, py_object, py_object, py_object)([1], [2]))
for op in ("Repeat", "InPlaceRepeat"):
    print(api("Sequence_" + op, py_object, py_object, c_ssize_t)([1], 3))
data = {}
print(api("Object_SetItem", c_int, py_object, py_object, py_object)(
    data, 1, 2), data)


make = api("Slice_New", py_object, py_object, py_object, py_object)
unpack = api("Slice_Unpack", c_int, py_object, c_void_p, c_void_p, c_void_p)
adjust = api("Slice_AdjustIndices", c_ssize_t, c_ssize_t, c_void_p,
             c_void_p, c_ssize_t)
for s in (make(1, 9, 2), make(None, None, -2), make(-18, -3, None)):
    a, b, step = c_ssize_t(), c_ssize_t(), c_ssize_t()
    unpack(s, byref(a), byref(b), byref(step))
    n = adjust(7, byref(a), byref(b), step)
    print(s, a.value, b.value, step.value, n)
