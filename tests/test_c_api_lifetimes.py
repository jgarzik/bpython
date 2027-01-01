"""How objects, types and modules from C begin and end."""
import _xxsubinterpreters as interpreters
import gc
import os
import subprocess
import sys
import tempfile
import weakref
from importlib.machinery import ExtensionFileLoader
from importlib.util import module_from_spec, spec_from_loader

SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffi",
                      "lifetimes.c")
folder = tempfile.TemporaryDirectory()
FILE = os.path.join(folder.name, "lifetimes.so")
subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                "-I/usr/include/python3.12", "-o", FILE, SOURCE], check=True)


def load():
    loader = ExtensionFileLoader("lifetimes", FILE)
    module = module_from_spec(spec_from_loader("lifetimes", loader))
    loader.exec_module(module)
    return module


lifetimes = load()
Raw, Phoenix, Both = lifetimes.Raw, lifetimes.Phoenix, lifetimes.Both

print("fields of a new object")


class SubRaw(Raw):
    pass


for tp in Raw, SubRaw:
    clear = []
    for _ in range(50):
        objects = [tp() for _ in range(20)]
        clear += [v.is_clear() for v in objects]
        for v in objects:
            v.fill("item")
        del objects, v
    print(len(clear), all(clear))

print("weak references to an object that its finalizer keeps")


class SubPhoenix(Phoenix):
    pass


for tp in Phoenix, SubPhoenix:
    kept, calls = [], []
    v = tp(kept)
    ref = weakref.ref(v, lambda r: calls.append("end"))
    del v
    print(len(kept), ref() is kept[0], calls)
    # Without the collector's flag for it, the finalizer runs each time.
    kept.clear()
    print(len(kept), ref() is not None, calls)
    v = tp()
    ref = weakref.ref(v, lambda r: calls.append("second"))
    del v
    print(ref(), calls)

print("two static bases")
v = Both()
print(Both.__bases__, Both.__mro__, repr(v), str(v), v.method())
print([Both in base.__subclasses__() for base in Both.__bases__])

print("a module with a type in its state")
before = lifetimes.count_frees()
for _ in range(5):
    module = load()
    type_ref, v = weakref.ref(module.Own), module.Raw()
    del module, v
    gc.collect()
    print(type_ref(), lifetimes.count_frees() - before)

print("the dict of a static type", Raw.noted)
# CPython 3.12 crashes, or calls into a dict of an interpreter that ended.
if sys.implementation.name == "bpython":
    USE = f"""
FILE = {FILE!r}
from importlib.machinery import ExtensionFileLoader
from importlib.util import module_from_spec, spec_from_loader
loader = ExtensionFileLoader("lifetimes", FILE)
module = module_from_spec(spec_from_loader("lifetimes", loader))
loader.exec_module(module)
assert module.Raw.noted == "from the dict"
assert module.Both().method() == "method of Second"
"""
    for _ in range(4):
        one, two = interpreters.create(), interpreters.create()
        for interpreter in one, two:
            interpreters.run_string(interpreter, USE)
        interpreters.destroy(one)
        interpreters.destroy(two)
    load()
folder.cleanup()
