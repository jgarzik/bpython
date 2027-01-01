"""Native exception construction, traceback output and interpreter identity."""
import ctypes as c
import io

api = c.pythonapi
api.PyInterpreterState_Get.restype = c.c_void_p
api.PyInterpreterState_Main.restype = c.c_void_p
print(api.PyInterpreterState_Get() == api.PyInterpreterState_Main())
print(bool(api.PyErr_PrintEx))
create = api.PyUnicodeDecodeError_Create
create.argtypes = [c.c_char_p, c.c_char_p, c.c_ssize_t, c.c_ssize_t,
                   c.c_ssize_t, c.c_char_p]
create.restype = c.py_object
print(create(b"ascii", b"\x00\xff", 2, 1, 2, b"invalid").args)
try:
    1 / 0
except ZeroDivisionError as e:
    out = io.StringIO()
    print(api.PyTraceBack_Print(c.py_object(e.__traceback__), c.py_object(out)))
    print(out.getvalue().splitlines()[0], "in <module>" in out.getvalue())
