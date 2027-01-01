"""An extension module that was compiled for CPython, from its test suite."""
import _imp
import glob
import importlib.machinery
import importlib.util
import sys

LIB = "/usr/lib/python3.12/lib-dynload"


def stack_permissions():
    with open("/proc/self/maps") as maps:
        for line in maps:
            if line.rstrip().endswith("[stack]"):
                return line.split()[1]
    raise AssertionError("main stack mapping not found")


def load(name, path):
    loader = importlib.machinery.ExtensionFileLoader(name, path)
    spec = importlib.util.spec_from_file_location(name, path, loader=loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def attempt(f, *args, **kwargs):
    try:
        print("  ->", f(*args, **kwargs))
    except Exception as e:
        print("  ", type(e).__name__, e)


print([s.replace("aarch64", "x86_64") for s in _imp.extension_suffixes()])

[path] = glob.glob(f"{LIB}/_ctypes_test.*.so")
before = stack_permissions()
m = load("_ctypes_test", path)
assert stack_permissions() == before, "loading changed stack permissions"
print(type(m), m.__name__, m.__doc__, m.__file__ == path)
print(m.__spec__.origin == path, type(m.__loader__).__name__)
print(sorted(n for n in vars(m) if not n.startswith("__")))

print("functions")
f = m.func_si
print(f, type(f), f.__name__, f.__qualname__, f.__module__)
print(f.__self__ is m, f.__doc__, f.__text_signature__)
attempt(f, "text", 5)
attempt(f, "\xe4\u20ac\U0001f600", -2**31)
attempt(f, "text", 2**31)
attempt(f, "text", -2**31 - 1)
attempt(f, "text", 2**70)
attempt(f, "text", True)
attempt(f, "text", 1.5)
attempt(f, "text")
attempt(f)
attempt(f, "a", 1, 2)
attempt(f, 1, 2)
attempt(f, None, 2)
attempt(f, "a\0b", 2)
attempt(f, "\ud800", 2)
attempt(f, s="a", i=2)
attempt(m.func)
attempt(m.func, 1)
attempt(m.func, a=1)

print("many calls")
for i in range(20000):
    f(str(i) * 3, i)
    f("\u20ac" * (i % 9), i << 5)
print(sys.getrefcount(m.func) < 10)

print("load again")
m2 = load("_ctypes_test", path)
print(m2 is m, m2.func is m.func)
m3 = load("pkg._ctypes_test", path)
print(m3.__name__, m3.func)
del m2, m3

print("errors")
attempt(load, "no_such_name", path)
attempt(load, "n\xe4me", path)
try:
    load("missing", LIB + "/missing.so")
except ImportError as e:
    print("  ", e, e.name, e.path == LIB + "/missing.so")
attempt(_imp.create_dynamic, None)
