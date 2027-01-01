"""Py_buffer layout, sharing and release across the native boundary."""
import array
from ctypes import (POINTER, Structure, byref, c_char_p, c_int, c_ssize_t,
                    c_ubyte, c_void_p, py_object, pythonapi, string_at)


class Buffer(Structure):
    _fields_ = [
        ("buf", c_void_p), ("obj", c_void_p),
        ("length", c_ssize_t), ("itemsize", c_ssize_t),
        ("readonly", c_int), ("ndim", c_int),
        ("format", c_char_p), ("shape", POINTER(c_ssize_t)),
        ("strides", POINTER(c_ssize_t)), ("suboffsets", c_void_p),
        ("internal", c_void_p),
    ]


acquire = pythonapi.PyObject_GetBuffer
acquire.argtypes = py_object, POINTER(Buffer), c_int
acquire.restype = c_int
release = pythonapi.PyBuffer_Release
release.argtypes = POINTER(Buffer),
release.restype = None


def check(exporter, flags):
    view = Buffer()
    try:
        acquire(exporter, byref(view), flags)
    except Exception as exc:
        print(type(exc).__name__)
        return
    print(view.obj == id(exporter), view.length, view.itemsize, view.readonly,
          view.ndim, view.format, view.shape[:view.ndim] if view.shape else None,
          view.strides[:view.ndim] if view.strides else None)
    if view.length:
        print(string_at(view.buf, view.itemsize))
    release(byref(view))
    print(view.obj is None)
    release(byref(view))


for value in (b"abc", b"", bytearray(b"data"), array.array("i", [1, 2]),
              memoryview(b"12345")[::-2], memoryview(bytearray(b"abcdef"))[2:],
              memoryview(b"abcdef").cast("B", (2, 3)), 1):
    check(value, 0)
    check(value, 0x11c)
check(b"readonly", 1)
data = bytearray(b"abc")
alias = memoryview(data)
b = Buffer()
acquire(data, byref(b), 1)
c_ubyte.from_address(b.buf).value = 65
print(data, alias.tobytes())
alias.release()
try:
    data.append(0)
except BufferError:
    print("held")
release(byref(b))
data.append(0)
print(data)

# Consumers can move a descriptor while retaining the one export.
for _ in range(100):
    original = Buffer()
    acquire(data, byref(original), 0x11c)
    moved = Buffer.from_buffer_copy(original)
    del original
    assert moved.shape[0] == len(data)
    release(byref(moved))
data.clear()
print(len(data))

# PyMemoryView_GET_BUFFER points into the object, without acquisition.
make = pythonapi.PyMemoryView_FromObject
make.argtypes = py_object,
make.restype = py_object
source = bytearray(b"abcdef")
with make(memoryview(source)[::-2]) as m:
    native = Buffer.from_address(id(m) + 56)
    valid = native.obj == id(source) and native.length == 3
    print(valid)
    if valid:
        print(native.format, native.ndim, native.shape[0], native.strides[0])
        print(native.suboffsets, native.readonly)
        c_ubyte.from_address(native.buf).value = 88
    print(source)
