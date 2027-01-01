"""The functions of the C API for dicts and namespaces, through ctypes."""
import sys
from ctypes import (c_char_p, c_int, c_ssize_t, c_void_p, py_object,
                    pythonapi)


def api(name, result, *args):
    f = pythonapi[name]
    f.restype = result
    f.argtypes = args
    return f


def attempt(f, *args):
    try:
        print("  ->", f(*args))
    except Exception as e:
        # Some messages start with the line in the source of CPython.
        print("  ", type(e).__name__, str(e).split(": ")[-1])


class Hostile:
    """A key that breaks when it is compared or hashed."""

    def __init__(self, hashes):
        self.hashes = hashes

    def __hash__(self):
        if self.hashes:
            return hash("key")
        raise RuntimeError("no hash")

    def __eq__(self, other):
        raise RuntimeError("no comparison")


o = py_object
new = api("PyDict_New", o)
set_item = api("PyDict_SetItem", c_int, o, o, o)
set_text = api("PyDict_SetItemString", c_int, o, c_char_p, o)
del_item = api("PyDict_DelItem", c_int, o, o)
del_text = api("PyDict_DelItemString", c_int, o, c_char_p)
# These return borrowed references, so only look at the address.
get = api("PyDict_GetItem", c_void_p, o, o)
get_text = api("PyDict_GetItemString", c_void_p, o, c_char_p)
get_error = api("PyDict_GetItemWithError", c_void_p, o, o)
contains = api("PyDict_Contains", c_int, o, o)
size = api("PyDict_Size", c_ssize_t, o)
clear = api("PyDict_Clear", None, o)
copy = api("PyDict_Copy", o, o)

print("entries")
d = new()
print(d, type(d), sys.getrefcount(d))
value = object()
count = sys.getrefcount(value)
print(set_item(d, 1, value), set_text(d, "k\u00e4y".encode(), value))
print(list(d) == [1, "k\u00e4y"], sys.getrefcount(value) - count)
print(get(d, 1) == id(value), get_text(d, "k\u00e4y".encode()) == id(value))
print(get_error(d, 1) == id(value), sys.getrefcount(value) - count)
print(get(d, 2), get_text(d, b"none"), get_error(d, 2))
print(contains(d, 1), contains(d, 2), size(d))
c = copy(d)
print(c == d, c is d)
print(del_item(d, 1), del_text(d, "k\u00e4y".encode()), d)
print(sys.getrefcount(value) - count)
clear(c)
print(c, size(c), sys.getrefcount(value) - count)

print("missing keys")
attempt(del_item, d, 5)
attempt(del_text, d, b"none")

print("errors of keys")
full = {"key": 1}
for hashes in False, True:
    key = Hostile(hashes)
    print(get(full, key))
    for f in get_error, contains, del_item:
        attempt(f, full, key)
    attempt(set_item, full, key, 1)
attempt(get_error, full, [])
attempt(set_text, full, b"\xff", 1)
attempt(del_text, full, b"\xff")
print(get_text(full, b"\xff"), full)

print("no dict")
print(get([], 1), get_text([], b"a"), clear([]))
for f, *args in ((set_item, 1, 1), (set_text, b"a", 1), (del_item, 1),
                 (get_error, 1), (size,), (copy,)):
    attempt(f, [], *args)


class Child(dict):
    def __getitem__(self, key):
        return "not used"


print("subclass")
child = Child(a=value)
print(get_text(child, b"a") == id(dict.get(child, "a")), size(child))
print(type(copy(child)))

print("namespaces")
namespace = api("_PyNamespace_New", o, o)
plain = {"b": 2, "a": 1}
n = namespace(plain)
print(n, type(n).__name__)
n.c = 3
print(n, plain)
