"""Extension capsules borrow names and pass their context to destructors."""
import gc
import sys
from ctypes import (CFUNCTYPE, c_char_p, c_int, c_void_p,
                    create_string_buffer, py_object, pythonapi)


def api(name, result, *args):
    f = pythonapi["PyCapsule_" + name]
    f.restype = result
    f.argtypes = args
    return f


new = api("New", py_object, c_void_p, c_char_p, c_void_p)
valid = api("IsValid", c_int, py_object, c_char_p)
get = api("GetPointer", c_void_p, py_object, c_char_p)
context = api("GetContext", c_void_p, c_void_p)
load = api("Import", c_void_p, c_char_p, c_int)
rename = api("SetName", c_int, py_object, c_char_p)
seen = []


@CFUNCTYPE(None, c_void_p)
def destroyed(address):
    seen.append(context(address))


name = create_string_buffer(b"sys.example")
cap = new(123, None, destroyed)
print(valid(cap, None), valid(cap, b""), valid(5, None))
print(get(cap, None), context(id(cap)))
print(api("SetContext", c_int, py_object, c_void_p)(cap, 321))
print(rename(cap, name))
print(valid(cap, None), valid(cap, b"sys.example"), get(cap, b"sys.example"))
sys.example = cap
print(load(b"sys.example", 0))
del sys.example
for func, args in ((new, (None, None, None)), (get, (cap, b"x")),
                   (get, (1, None)), (load, (b"sys.version", 0))):
    try:
        func(*args)
    except Exception as exc:
        print(type(exc).__name__, exc)
del args, cap
gc.collect()
print(seen)
