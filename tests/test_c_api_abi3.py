"""ABI entry points used by Cython's limited API builds."""
import ctypes as c
import sys


def api(name, result, *args):
    f = c.pythonapi[name]
    f.argtypes = args
    f.restype = result
    return f


obj, ptr, text = c.py_object, c.c_void_p, c.c_char_p
size = c.c_size_t
print(api("Py_GetVersion", text)().decode() == sys.version)
original = sys.version
sys.version = "overridden"
print(api("Py_GetVersion", text)().decode() == original)
sys.version = original
print(api("PyVectorcall_NARGS", size, size)((1 << 63) | 13))
print(bool(api("PyCFunction_GetFunction", ptr, obj)(len)))
items = []
print(api("PyCFunction_GetSelf", ptr, obj)(items.append) == id(items))
inc = api("_Py_IncRef", None, obj)
dec = api("_Py_DecRef", None, obj)
before = sys.getrefcount(items)
inc(items)
print(sys.getrefcount(items) - before)
dec(items)
print(sys.getrefcount(items) - before)
compile_code = api("Py_CompileString", obj, text, text, c.c_int)
evaluate = api("PyEval_EvalCode", obj, obj, obj, ptr)
code = compile_code(b"x + 1", b"probe.py", 258)
print(evaluate(code, {"x": 41}, None))

info = api("PyErr_GetExcInfo", None, ptr, ptr, ptr)
restore = api("PyErr_SetExcInfo", None, ptr, ptr, ptr)
try:
    raise ValueError("problem")
except ValueError as ex:
    saved = [ptr() for _ in range(3)]
    info(*(c.byref(word) for word in saved))
    print([word.value for word in saved] == list(map(id, sys.exc_info())))
    restore(None, None, None)
    print(sys.exception() is None)
    restore(*saved)
    print(sys.exception() is ex)
