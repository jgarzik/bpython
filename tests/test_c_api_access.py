"""String attributes, imports, bound calls and generic aliases via C."""
from ctypes import (c_char_p, c_double, c_int, c_size_t, c_ssize_t,
                    c_void_p, py_object, pythonapi)


def api(name, result, *args):
    f = pythonapi[name]
    f.restype = result
    f.argtypes = args
    return f


class Example:
    def __getattr__(self, name):
        raise RuntimeError(name)


obj = Example()
get = api("PyObject_GetAttrString", py_object, py_object, c_char_p)
has = api("PyObject_HasAttrString", c_int, py_object, c_char_p)
put = api("PyObject_SetAttrString", c_int, py_object, c_char_p, py_object)
print(has(obj, b"key"), put(obj, b"key", 17), has(obj, b"key"))
print(get(obj, b"key"))
print(api("PyMapping_GetItemString", py_object, py_object, c_char_p)(
    vars(obj), b"key"))
print(api("Py_GenericAlias", py_object, py_object, py_object)(dict, (str, int)))
print(api("PyDictProxy_New", py_object, py_object)(vars(obj))["key"])
print(api("PyMethod_New", py_object, py_object, py_object)(len, [3, 4])())
for value in (b"abc", bytearray(b"xyz"), 19):
    print(api("PyObject_CheckBuffer", c_int, py_object)(value))
print(api("PyMemoryView_FromObject", py_object, py_object)(b"abc").tolist())
for n in (0.5, -1.0, 1.2e100, float("inf")):
    print(api("_Py_HashDouble", c_ssize_t, py_object, c_double)(n, n))
print(api("PyImport_ImportModule", py_object, c_char_p)(b"os.path").__name__)
print(api("PyImport_Import", py_object, py_object)("os.path").__name__)
call = api("PyObject_Call", py_object, py_object, py_object, py_object)
print(call(pow, (3, 4), {"mod": 5}))
print(api("PyObject_CallObject", py_object, py_object, py_object)(pow, (3, 4)))
vector = api("PyObject_Vectorcall", py_object, py_object, c_void_p,
             c_size_t, py_object)
args = (py_object * 3)(3, 4, 5)
print(vector(pow, args, 2, ("mod",)))
method = api("PyObject_VectorcallMethod", py_object, py_object, c_void_p,
             c_size_t, c_void_p)
print(method("replace", (py_object * 3)("read", "r", "b"), 3, None))
print(api("PyVectorcall_Call", py_object, py_object, py_object,
          py_object)(pow, (3, 4), {"mod": 5}))
