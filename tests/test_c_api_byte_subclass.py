"""Native code can populate bytes subclasses through their raw payload."""
import ctypes as c


class Native(bytes):
    pass


allocate = c.pythonapi.PyType_GenericAlloc
allocate.argtypes = c.py_object, c.c_ssize_t
allocate.restype = c.c_void_p
length = c.pythonapi.PyBytes_Size
length.argtypes = c.py_object,
length.restype = c.c_ssize_t
for n in (1, 7, 8, 9, 128):
    address = allocate(Native, n)
    c.memmove(address + 32, b'x' * n, n)
    obj = c.cast(address, c.py_object).value
    c.pythonapi.Py_DecRef(c.py_object(obj))
    print(length(obj), len(obj), obj == b'x' * n)
