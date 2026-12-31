"""The C API takes a number's struct at any address that malloc may return."""
import mmap
import struct
from ctypes import (CDLL, c_int, c_long, c_size_t, c_void_p, memmove,
                    py_object, pythonapi)

MAP_FIXED_NOREPLACE = 0x100000
FAILED = c_void_p(-1).value

c_mmap = CDLL(None).mmap
c_mmap.restype = c_void_p
c_mmap.argtypes = c_void_p, c_size_t, c_int, c_int, c_int, c_long


def page_near(address):
    """A new page in the same terabyte as `address`, but far from it."""
    start = address >> 40 << 40
    flags = mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS | MAP_FIXED_NOREPLACE
    for gigabytes in range(1000, 100, -7):
        page = c_mmap(start + (gigabytes << 30), mmap.PAGESIZE,
                      mmap.PROT_READ | mmap.PROT_WRITE, flags, -1, 0)
        if page != FAILED:
            return page
    raise AssertionError("no page is free")


page = page_near(id(object()))

# A PyLongObject with one digit, and a PyFloatObject.
an_int = struct.pack("qQQIxxxx", 1000, id(int), 1 << 3, 12345)
a_float = struct.pack("qQd", 1000, id(float), 2.5)
memmove(page, an_int, len(an_int))
memmove(page + 64, a_float, len(a_float))

as_long = pythonapi.PyLong_AsLong
as_long.argtypes = [c_void_p]
as_long.restype = c_long
print(as_long(page))

print(py_object.from_buffer(c_void_p(page)).value)
print(py_object.from_buffer(c_void_p(page + 64)).value)
