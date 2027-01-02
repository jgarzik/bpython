"""Populate C-owned sequences before exposing them to Python."""
from ctypes import (c_int, c_ssize_t, c_void_p, py_object, pythonapi)


def api(name, result, *args):
    f = pythonapi["Py" + name]
    f.restype = result
    f.argtypes = args
    return f


keep = api("_IncRef", None, py_object)
drop = api("_DecRef", None, c_void_p)
for cls in ("Tuple", "List"):
    new = api(cls + "_New", c_void_p, c_ssize_t)
    put = api(cls + "_SetItem", c_int, c_void_p, c_ssize_t, py_object)
    size = api(cls + "_Size", c_ssize_t, c_void_p)
    data = new(2)
    values = (["one"], {"two": 2}, ["three"])
    for index, item in enumerate(values):
        keep(item)
        print(put(data, index % 2, item))
    print(size(data))
    if cls == "Tuple":
        get = api("Tuple_GetItem", c_void_p, c_void_p, c_ssize_t)
        print(get(data, 0) == id(values[2]))
        take = api("Tuple_GetSlice", py_object, c_void_p, c_ssize_t, c_ssize_t)
        print(take(data, -2, 10), take(data, 1, 2))
    else:
        print(api("List_AsTuple", py_object, c_void_p)(data))
    keep(item)
    try:
        put(data, 7, item)
    except Exception as exc:
        print(type(exc).__name__)
    drop(data)
pack = api("Tuple_Pack", py_object, c_ssize_t, py_object, py_object)
print(pack(2, "xy", 35))
