"""The functions of the C API for modules, called through ctypes."""
import ctypes
import gc
import sys
import warnings
from ctypes import (CFUNCTYPE, POINTER, PYFUNCTYPE, Structure, addressof,
                    byref, c_char_p, c_double, c_int, c_long, c_ssize_t,
                    c_void_p, cast, py_object, pythonapi)


class MethodDef(Structure):
    _fields_ = [("name", c_char_p), ("function", c_void_p),
                ("flags", c_int), ("doc", c_char_p)]


class ModuleDef(Structure):
    _fields_ = [("refs", c_ssize_t), ("type", c_void_p), ("init", c_void_p),
                ("index", c_ssize_t), ("copy", c_void_p), ("name", c_char_p),
                ("doc", c_char_p), ("size", c_ssize_t),
                ("methods", POINTER(MethodDef)), ("slots", c_void_p),
                ("traverse", c_void_p), ("clear", c_void_p),
                ("free", c_void_p)]


class ClockInfo(Structure):
    _fields_ = [("implementation", c_char_p), ("monotonic", c_int),
                ("adjustable", c_int), ("resolution", c_double)]


def api(name, result, *args):
    f = pythonapi[name]
    f.restype = result
    f.argtypes = args
    return f


def attempt(f, *args):
    try:
        print("  ->", f(*args))
    except Exception as e:
        # Some messages start with the line in the source of CPython.
        print("  ", type(e).__name__, str(e).split(": ")[-1])


create2 = api("PyModule_Create2", py_object, c_void_p, c_int)
new = api("PyModule_New", py_object, c_char_p)
new_object = api("PyModule_NewObject", py_object, py_object)
get_dict = api("PyModule_GetDict", c_void_p, py_object)  # borrowed
get_name = api("PyModule_GetName", c_char_p, py_object)
get_name_object = api("PyModule_GetNameObject", py_object, py_object)
get_filename = api("PyModule_GetFilename", c_char_p, py_object)
get_filename_object = api("PyModule_GetFilenameObject", py_object, py_object)
get_def = api("PyModule_GetDef", c_void_p, py_object)
get_state = api("PyModule_GetState", c_void_p, py_object)
add_ref = api("PyModule_AddObjectRef", c_int, py_object, c_char_p, py_object)
add_object = api("PyModule_AddObject", c_int, py_object, c_char_p, c_void_p)
add_null = api("PyModule_AddObjectRef", c_int, py_object, c_char_p, c_void_p)
add_int = api("PyModule_AddIntConstant", c_int, py_object, c_char_p, c_long)
add_text = api("PyModule_AddStringConstant", c_int, py_object, c_char_p,
               c_char_p)
add_functions = api("PyModule_AddFunctions", c_int, py_object, c_void_p)
set_doc = api("PyModule_SetDocString", c_int, py_object, c_char_p)
find = api("PyState_FindModule", c_void_p, c_void_p)
state_add = api("PyState_AddModule", c_int, py_object, c_void_p)
state_remove = api("PyState_RemoveModule", c_int, c_void_p)
new_error = api("PyErr_NewException", py_object, c_char_p, c_void_p, c_void_p)
new_error_doc = api("PyErr_NewExceptionWithDoc", py_object, c_char_p, c_char_p,
                    c_void_p, c_void_p)

print("new")
m = new(b"a.b")
print(m, sorted(vars(m).items()))
print(get_dict(m) == id(vars(m)), get_name(m), get_name_object(m))
print(new_object("n\xe4me").__name__)
m.__file__ = "/x\u20ac"
print(get_filename(m), get_filename_object(m))
print(get_def(m), get_state(m))

print("add")
value = []
count = sys.getrefcount(value)
print(add_ref(m, b"value", value), m.value is value)
print(sys.getrefcount(value) - count)
# PyModule_AddObject steals the reference if it works.
item = []
incref = api("Py_IncRef", None, py_object)
decref = api("Py_DecRef", None, py_object)
incref(item)
print(add_object(m, b"item", id(item)), m.item is item)
print(sys.getrefcount(item))
incref(item)
attempt(add_object, 5, b"item", id(item))
print(sys.getrefcount(item))
decref(item)
print(sys.getrefcount(item))
incref(None)
decref(None)
print(add_int(m, b"number", -2**63), m.number)
print(add_text(m, b"text", b"\xe2\x82\xac"), m.text)
print(set_doc(m, b"the doc"), m.__doc__)

print("not a module")
for f in (get_dict, get_name, get_name_object, get_filename,
          get_filename_object, get_def, get_state):
    attempt(f, 5)
attempt(add_ref, 5, b"a", 1)
attempt(add_null, m, b"a", None)
attempt(add_int, 5, b"a", 1)
attempt(add_text, 5, b"a", b"b")
for name in 5, None:
    m.__name__ = m.__file__ = name
    attempt(get_name, m)
    attempt(get_filename, m)
del m.__name__, m.__file__
attempt(get_name_object, m)
attempt(get_filename_object, m)

print("definition")
NOARGS, O, STATIC = 4, 8, 0x20
Function = PYFUNCTYPE(py_object, c_void_p, c_void_p)
Free = PYFUNCTYPE(None, c_void_p)
hello = Function(lambda slf, arg: "hello")
free_calls = []
free = Free(lambda m: free_calls.append(1))


tables = []     # functions refer to their row for ever


def methods(*rows):
    table = (MethodDef * (len(rows) + 1))()
    tables.append(table)
    for row, (name, flags) in zip(table, rows):
        row.name = name
        row.function = cast(hello, c_void_p)
        row.flags = flags
        row.doc = name + b"($module)\n--\n\nDoc of " + name
    return table


def definition(name, size=-1, table=None, **fields):
    d = ModuleDef(refs=1, name=name, size=size, **fields)
    if table is not None:
        d.methods = table
    return d


d = definition(b"mod", 16, methods((b"hello", NOARGS)), doc=b"Doc.",
               free=cast(free, c_void_p))
m = create2(byref(d), 1013)
print(m, m.__doc__, list(vars(m)))
print(m.hello(), m.hello.__module__, m.hello.__doc__,
      m.hello.__text_signature__, m.hello.__self__ is m)
print(get_def(m) == addressof(d), d.index > 0, d.init, d.copy)
state = get_state(m)
print(ctypes.string_at(state, 16))
other = create2(byref(d), 1013)
print(other is m, get_state(other) != state)
index = d.index
create2(byref(d), 1013)
print(d.index == index, len(free_calls))
del other
gc.collect()
print(len(free_calls))

print("no state, no doc")
d2 = definition(b"mod2")
m2 = create2(byref(d2), 1013)
print(m2.__doc__, get_state(m2), d2.index != d.index)

print("more functions")
print(add_functions(m2, methods((b"one", NOARGS), (b"two", O))))
print(m2.one(), m2.two(1), m2.two.__module__)
attempt(add_functions, m2, methods((b"bad", NOARGS | STATIC)))

print("wrong definitions")
attempt(create2, byref(definition(b"slots", 0, slots=1)), 1013)
with warnings.catch_warnings(record=True) as seen:
    warnings.simplefilter("always")
    print(create2(byref(d2), 3).__name__)
    print(create2(byref(d2), 1012).__name__)
    print([(w.category.__name__, str(w.message)) for w in seen])
    warnings.simplefilter("error")
    attempt(create2, byref(d2), 1012)

print("modules by definition")
print(find(byref(d)))
print(state_add(m, byref(d)), find(byref(d)) == id(m))
print(state_remove(byref(d)), find(byref(d)))
print(state_add(m2, byref(d)), find(byref(d)) == id(m2))
count = sys.getrefcount(m2)
state_remove(byref(d))
print(sys.getrefcount(m2) - count)
slots = definition(b"slots", 0, slots=1)
print(find(byref(slots)), find(byref(definition(b"unknown"))))
attempt(state_add, m, byref(slots))
attempt(state_remove, byref(slots))

del m
gc.collect()
print(len(free_calls))

print("exceptions")
E1 = new_error(b"pkg.mod.E1", None, None)
print(E1, E1.__bases__, E1.__module__, E1.__name__, E1.__doc__)
bases = (KeyError, AttributeError)
space = {"x": 1}
E2 = new_error(b"mod.E2", id(E1), id(space))
E3 = new_error_doc(b"mod.E3", b"What it means.", id(bases), None)
print(E2.__bases__, E2.x, space)
print(E3.__bases__, E3.__doc__)
own = {"__module__": "own"}
print(new_error_doc(b"mod.E4", b"Doc", None, id(own)), sorted(own))
attempt(new_error, b"nodot", None, None)
new_error.argtypes = c_char_p, py_object, c_void_p
attempt(new_error, b"a.b", 5, None)

print("small values")
print(api("PyFloat_FromDouble", py_object, c_double)(-2.5))
from_text = api("PyUnicode_FromString", py_object, c_char_p)
print(from_text(b"\xe2\x82\xac"), from_text(b""))
attempt(from_text, b"ab\xff")

print("clocks")
seconds = api("_PyTime_AsSecondsDouble", c_double, ctypes.c_int64)
print([seconds(t) for t in (0, 10**9, -3 * 10**9, 1, 1500000000, 2**63 - 1)])
for name in "Monotonic", "System", "PerfCounter":
    clock = name if name == "PerfCounter" else f"{name}Clock"
    now, info = ctypes.c_int64(), ClockInfo()
    f = api(f"_PyTime_Get{clock}WithInfo", c_int, c_void_p, c_void_p)
    print(clock, f(byref(now), byref(info)), now.value > 0)
    print("  ", info.implementation, info.monotonic, info.adjustable,
          info.resolution)
    print("  ", f(byref(now), None))
    print("  ", api(f"_PyTime_Get{clock}", ctypes.c_int64)() >= now.value)
