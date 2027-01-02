"""Acquire a native strided buffer and release it after its last view."""
import ctypes as c
from pathlib import Path
import subprocess
import tempfile


class Slot(c.Structure):
    _fields_ = [("id", c.c_int), ("fn", c.c_void_p)]


class Spec(c.Structure):
    _fields_ = [("name", c.c_char_p), ("size", c.c_int), ("item", c.c_int),
                ("flags", c.c_int), ("slots", c.c_void_p)]


factory = c.pythonapi.PyType_FromSpec
factory.argtypes = c.POINTER(Spec),
factory.restype = c.py_object
with tempfile.TemporaryDirectory() as tmp:
    src = Path(__file__).parent / "capi" / "buffer_slots.c"
    lib = str(Path(tmp) / "exporter.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-o", lib, str(src)], check=True)
    dll = c.PyDLL(lib)
slots = (Slot * 3)()
slots[0] = Slot(1, c.cast(dll.acquire, c.c_void_p))
slots[1] = Slot(2, c.cast(dll.release, c.c_void_p))
spec = Spec(b"native.Exporter", 24, 0, 0, c.addressof(slots))
exporter = factory(c.byref(spec))()
try:
    bytearray(10).find(exporter)
except BufferError as exc:
    print(exc)
view = memoryview(exporter)
print(view.obj is exporter, view.format, view.ndim, view.nbytes)
print(view.shape, view.strides, view.tolist())
print(view.readonly, view.contiguous, dll.exports())
view[0, 2] = 42
other = view[::-1]
view.release()
print(other.tolist(), dll.first(), dll.exports())
other.release()
print(dll.exports())
for _ in range(100):
    with memoryview(exporter) as m:
        assert m[0, 2] == 42
print(dll.exports())

slots[0] = Slot(1, c.cast(dll.zero_width, c.c_void_p))
slots[1] = Slot(0, None)
spec.name = b"native.ZeroWidth"
zero = factory(c.byref(spec))()
with memoryview(zero) as view:
    print(view.itemsize, view.shape, view.strides, view.nbytes, view.tobytes())
