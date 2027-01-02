"""Import cache, type and instance attributes, and native method calls."""
import ctypes as ct
from pathlib import Path
import subprocess
import sys
import tempfile


def api(name, result, *args, lib=ct.pythonapi):
    fn = lib[name]
    fn.restype = result
    fn.argtypes = args
    return fn


obj, ptr = ct.py_object, ct.c_void_p
integer = ct.c_int
modules = api("PyImport_GetModuleDict", ptr)
add = api("PyImport_AddModule", ptr, ct.c_char_p)
get = api("PyImport_GetModule", obj, obj)
find = api("PyImport_GetModule", ptr, obj)
level = api("PyImport_ImportModuleLevelObject", obj, obj, obj, obj, obj,
            integer)
name = "_test_new_extension"
print(modules() == id(sys.modules), find(name))
print(add(name.encode()) == id(sys.modules[name]))
print(get(name) is sys.modules[name], get(name).__name__)
sys.modules[name] = None
print(get(name) is None)
print(add(name.encode()) == id(sys.modules.pop(name)))
print(level("os.path", {}, {}, (), 0).__name__)
print(level("os.path", {}, {}, ("join",), 0).__name__)
print(level("util", {"__package__": "importlib"}, {}, (), 1).__name__)


class Base:
    attr = "attribute"

    @property
    def prop(self):
        return 42

    @property
    def broken(self):
        raise ValueError("broken")


class Child(Base):
    pass


v = Child()
has = api("PyObject_HasAttr", integer, obj, obj)
assign = api("PyObject_SetAttr", integer, obj, obj, obj)
lookup = api("_PyType_Lookup", ptr, obj, obj)
dict_ptr = api("_PyObject_GetDictPtr", ct.POINTER(ptr), obj)
generic = api("_PyObject_GenericGetAttrWithDict", obj, obj, obj, obj, integer)
quiet = api("_PyObject_GenericGetAttrWithDict", ptr, obj, obj, ptr, integer)
print(lookup(Child, "prop") == id(Base.prop), lookup(Child, "missing"))
print(has(v, "prop"), has(v, "broken"), has(v, "missing"))
print(assign(v, "attr", 123), v.attr)
print(dict_ptr(v)[0] == id(v.__dict__), bool(dict_ptr(1)))
print(generic(v, "prop", {"prop": 9}, 0))
print(generic(v, "attr", {"attr": 9}, 0), generic(v, "attr", {}, 0))
print(quiet(v, "missing", None, 1))

validate = api("PyArg_ValidateKeywordArguments", integer, obj)
print(validate({"key": None}))
try:
    validate({1: 2})
except TypeError as exc:
    print(exc)
vector = api("PyObject_VectorcallDict", obj, obj, ptr, ct.c_size_t, obj)
print(vector(lambda *a, **k: (a, k), (obj * 2)(7, "q"), 2, {"kw": 123}))

with tempfile.TemporaryDirectory() as tmp:
    source = Path(__file__).parent / "capi" / "lookup.c"
    lib = str(Path(tmp) / "lookup.so")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-shared",
                    "-fPIC", "-o", lib, str(source)], check=True)
    dll = ct.PyDLL(lib)
    make = api("make_method", obj, obj, obj, integer, lib=dll)
    method = make(v, "mod", 0)
    print(method.__name__, method.__doc__, method.__module__)
    print(method.__self__ is v, method(42))
    try:
        make(Base, "mod", 1)
    except SystemError as exc:
        print(exc)
    print(api("call_method", obj, obj, lib=dll)("banana"))
    named = api("call_named", obj, obj, obj, obj, lib=dll)
    print(named("abcd", "startswith", ("ab", "cd")))
    create = api("make_class_method", obj, obj, obj, lib=dll)
    bound = create(v, Base)
    print(bound(x=3) is Base, bound.__self__ is v)
    fields = ct.cast(id(bound), ct.POINTER(ptr))
    print(fields[3] == id(v), fields[7] == id(Base))
