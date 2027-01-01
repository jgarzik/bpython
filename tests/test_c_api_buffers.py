"""Py_buffer layout, sharing and release across the native boundary."""
import array
import struct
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

# C-only descriptors borrow the exporter for the lifetime of this block.
acquire(memoryview(source)[::-2], byref(b), 0x11c)
try:
    contiguous = pythonapi.PyBuffer_IsContiguous
    contiguous.argtypes = POINTER(Buffer), c_int
    print(contiguous(byref(b), ord("C")))
    ptr = pythonapi.PyBuffer_GetPointer
    ptr.argtypes = POINTER(Buffer), POINTER(c_ssize_t)
    ptr.restype = c_void_p
    print(string_at(ptr(byref(b), byref(c_ssize_t(1))), 1))
    dest = (c_ubyte * 3)()
    copy = pythonapi.PyBuffer_ToContiguous
    copy.argtypes = c_void_p, POINTER(Buffer), c_ssize_t, c_int
    print(copy(dest, byref(b), 3, ord("C")), bytes(dest))
    wrap = pythonapi.PyMemoryView_FromBuffer
    wrap.argtypes = POINTER(Buffer),
    wrap.restype = py_object
    with wrap(byref(b)) as view:
        print(view.obj, view.tolist())
    raw = pythonapi.PyMemoryView_FromMemory
    raw.argtypes = c_void_p, c_ssize_t, c_int
    raw.restype = py_object
    with raw(dest, 3, 0x200) as view:
        view[1] = 89
        print(view.obj, bytes(dest))
    as_c = pythonapi.PyMemoryView_GetContiguous
    as_c.argtypes = py_object, c_int, c_int
    as_c.restype = py_object
    with as_c(memoryview(source)[::-2], 0x100, ord("C")) as view:
        print(view.tobytes(), view.readonly)
finally:
    release(byref(b))

# Native packers inspect the size and number of values together.

packer = struct.Struct("2i4x")
hold = pythonapi.Py_IncRef
hold.argtypes = py_object,
hold.restype = None
hold(packer)
print((c_ssize_t * 2).from_address(id(packer) + 16)[:])
pythonapi.Py_DecRef(py_object(packer))

words = memoryview(array.array("i", range(8)))[::-2]
with as_c(words, 0x100, ord("C")) as view:
    print(view.format, view.shape, view.strides, view.tolist())
