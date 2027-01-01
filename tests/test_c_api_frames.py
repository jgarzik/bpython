"""C extension code metadata, frame identity and traceback chaining."""
import ctypes as ct
import gc
from pathlib import Path
import subprocess
import sys
import tempfile


def api(name, result, *args):
    f = ct.pythonapi[name]
    f.argtypes = args
    f.restype = result
    return f


ptr = ct.c_void_p
obj = ct.py_object
integer = ct.c_int
string = ct.c_char_p
enabled = api("PyGC_Enable", integer)
disabled = api("PyGC_Disable", integer)
enabled()
print(disabled(), disabled(), gc.isenabled(), enabled(), enabled(),
      gc.isenabled())
main = api("PyInterpreterState_Main", ptr)()
print(api("PyInterpreterState_GetID", ct.c_longlong, ptr)(main))
state = api("PyThreadState_Get", ptr)()
print(api("_PyThreadState_UncheckedGet", ptr)() == state)
print(api("PyThreadState_GetFrame", obj, ptr)(state) is sys._getframe())

empty = api("PyCode_NewEmpty", obj, string, string, integer)
code = empty(b"source.pyx", b"generated", 123)
print(code.co_filename, code.co_name, code.co_qualname, code.co_firstlineno)
print(code.co_code, code.co_linetable, code.co_stacksize)
try:
    exec(code, {})
except AssertionError:
    print("asserted")

new_code = api("PyUnstable_Code_NewWithPosOnlyArgs", obj, *(integer,) * 6,
               *(obj,) * 9, integer, obj, obj)
copy = new_code(1, 1, 0, 2, 1, 3, code.co_code, (), (), ("a", "b"),
                ("free",), ("a",), code.co_filename, code.co_name,
                "mod.generated", 321, code.co_linetable, b"")
print(copy.co_argcount, copy.co_posonlyargcount, copy.co_varnames,
      copy.co_freevars, copy.co_cellvars, copy.co_qualname, copy.co_firstlineno)

new_frame = api("PyFrame_New", obj, ptr, obj, obj, ptr)
g = {}
frame = new_frame(state, code, g, None)
print(frame.f_code is code, frame.f_globals is g, frame.f_back,
      frame.f_lineno, frame.f_lasti, gc.is_tracked(frame))
with tempfile.TemporaryDirectory() as tmp:
    src = Path(__file__).parent / "capi" / "frames.c"
    lib = str(Path(tmp) / "frames.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-o", lib, str(src)], check=True)
    probe = ct.PyDLL(lib)
    print(probe.detached())
    probe.append_frame.argtypes = obj, obj
    probe.append_frame.restype = obj
    try:
        raise ValueError("original")
    except ValueError as exc:
        old = exc.__traceback__
        probe.direct_fields.argtypes = obj,
        print(probe.direct_fields(exc), sys.exception() is exc)
        tb = probe.append_frame(frame, exc)
        print(tb is exc.__traceback__, tb.tb_frame is frame,
              tb.tb_next is old, tb.tb_lineno, tb.tb_lasti)
