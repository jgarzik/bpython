"""Native context variable defaults and tokens share Python state."""
from ctypes import (byref, c_char_p, c_int, c_ssize_t, c_void_p, py_object,
                    pythonapi)


def api(name, result, *args):
    f = pythonapi["Py" + name]
    f.restype = result
    f.argtypes = args
    return f


new = api("ContextVar_New", py_object, c_char_p, py_object)
get = api("ContextVar_Get", c_int, py_object, py_object, c_void_p)
put = api("ContextVar_Set", py_object, py_object, py_object)
reset = api("ContextVar_Reset", c_int, py_object, py_object)
var = new(b"number", 3)
print(var.name, var.get())
out = py_object()
print(get(var, 4, byref(out)), out.value)
token = put(var, 5)
print(get(var, 4, byref(out)), out.value, var.get())
print(reset(var, token), var.get())
try:
    reset(var, token)
except RuntimeError:
    print("used")

merge = api("Dict_Merge", c_int, py_object, py_object, c_int)
data = {"x": 2, "y": None}
del data["y"]
for override in (0, 1):
    print(merge(data, {"x": 7, "z": "three"}, override), data)
print(api("Dict_Values", py_object, py_object)(data))
advance = api("Dict_Next", c_int, py_object, c_void_p, c_void_p, c_void_p)
pos = c_ssize_t()
key = py_object()
value = py_object()
while advance(data, byref(pos), byref(key), byref(value)):
    print(key.value, value.value)
