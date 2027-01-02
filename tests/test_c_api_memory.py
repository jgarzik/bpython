"""Native reallocators preserve the old allocation when growth fails."""
from ctypes import (c_int, c_size_t, c_ssize_t, c_void_p,
                    memmove, py_object, pythonapi, string_at, byref)


def api(name, result, *args):
    f = pythonapi["Py" + name]
    f.restype = result
    f.argtypes = args
    return f


for prefix in ("Mem_Raw", "Mem_"):
    realloc = api(prefix + "Realloc", c_void_p, c_void_p, c_size_t)
    free = api(prefix + "Free", None, c_void_p)
    block = realloc(None, 4)
    memmove(block, b"xyz", 4)
    block = realloc(block, 128)
    print(string_at(block), realloc(block, -1), string_at(block))
    block = realloc(block, 0)
    print(block is not None)
    free(block)

extract = api("Bytes_AsStringAndSize", c_int, py_object, c_void_p, c_void_p)
pointer = api("Bytes_AsString", c_void_p, py_object)
size = api("Bytes_Size", c_ssize_t, py_object)
for data in (b"", b"abc", b"a\x00b"):
    out = c_void_p()
    length = c_ssize_t()
    print(extract(data, byref(out), byref(length)))
    print(out.value == pointer(data), length.value == size(data),
          string_at(out, length.value))
    try:
        print(extract(data, byref(out), None))
    except ValueError as exc:
        print(exc)
for f in (pointer, size):
    try:
        print(f("text"))
    except TypeError as exc:
        print(exc)
