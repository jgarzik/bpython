"""Extension modules in several interpreters of a process."""
import _xxsubinterpreters as interpreters
import ctypes
import glob
import os
import sys
import threading

from importlib.machinery import ExtensionFileLoader
from importlib.util import module_from_spec, spec_from_loader

[FILE] = glob.glob(
    "/usr/lib/python3.12/lib-dynload/_testmultiphase.*.so")

loader = ExtensionFileLoader("_testmultiphase", FILE)
_testmultiphase = module_from_spec(spec_from_loader("_testmultiphase", loader))
loader.exec_module(_testmultiphase)

PRELUDE = f"""
import gc, sys, weakref
from importlib.machinery import ExtensionFileLoader
from importlib.util import module_from_spec, spec_from_loader
from importlib.util import _incompatible_extension_module_restrictions

def load(name, disable_check=False):
    loader = ExtensionFileLoader(name, {FILE!r})
    spec = spec_from_loader(name, loader)
    with _incompatible_extension_module_restrictions(
            disable_check=disable_check):
        module = module_from_spec(spec)
        loader.exec_module(module)
    return module

def show(*args):
    print("  ", *args, flush=True)
"""

USE = """
m = load("_testmultiphase")
show(m.foo(1, 2), m.int_const, m.str_const, m.__name__)
e = m.Example()
e.demo_attribute = [e]
show(type(e), e.demo("text"), e.demo(5))
ref = weakref.ref(m.Example)
state = load("_testmultiphase_meth_state_access")
class Sub(state.StateAccessType):
    pass
s = Sub()
show(s.get_defining_module() is state, s.get_count(), s.increment_count_clinic(),
     s.get_count())
s.itself = s
gone = weakref.ref(Sub)
del s, Sub
gc.collect()
show(gone(), ref() is m.Example)
try:
    raise m.error("raised")
except m.error as error:
    show(type(error), error, isinstance(error, Exception))
again = load("_testmultiphase")
show(again is m, again.Example is m.Example, m.Str("abc"), len(m.Str("ab")))
"""


def run(title, interpreter, script):
    print(title, flush=True)
    try:
        interpreters.run_string(interpreter, PRELUDE + script)
    except interpreters.RunFailedError as e:
        print("  ", type(e).__name__, e, flush=True)


for isolated in False, True:
    one = interpreters.create(isolated=isolated)
    two = interpreters.create(isolated=isolated)
    run(f"first, isolated: {isolated}", one, USE)
    run("second", two, USE)
    run("first again", one, "show(m.foo(3, 4), e.demo('kept')); " + USE)
    for name in ("_test_shared_gil_only", "_testmultiphase_null_slots",
                 "_testmultiphase_negative_size"):
        for disable_check in True, False:
            run(f"{name}, check disabled: {disable_check}", two,
                f"show(load({name!r}, {disable_check}).__name__)")
    interpreters.destroy(one)
    run("without the first", two, USE)
    interpreters.destroy(two)

print("types that all interpreters share")
one = interpreters.create()
run("same addresses", one, f"""
show([id(x) == a for x, a in zip(
    (None, True, NotImplemented, ..., int, list, TypeError, type(sys)),
    {[id(x) for x in (None, True, NotImplemented, ..., int, list, TypeError,
                      type(threading))]})])""")
interpreters.destroy(one)

print("one after the other")
for i in range(20):
    one = interpreters.create(isolated=i % 2 == 0)
    interpreters.run_string(one, PRELUDE + """
m = load("_testmultiphase")
objects = [m.Example() for _ in range(200)]
for x in objects:
    x.others = objects
assert m.foo(20, 22) == 42
""")
    interpreters.destroy(one)

print("at the same time")
WORK = PRELUDE + """
m = load("_testmultiphase")
total = 0
for i in range(3000):
    e = m.Example()
    e.value = [e, str(i), i << 40]
    total += m.foo(i, 1 << 32)
    e.demo(str(i))
    if i % 500 == 0:
        gc.collect()
assert total == sum(range(3000)) + 3000 * (1 << 32), total
"""
for isolated in False, True:
    ends = []

    def work():
        one = interpreters.create(isolated=isolated)
        try:
            interpreters.run_string(one, WORK)
            ends.append("done")
        except interpreters.RunFailedError as e:
            ends.append(str(e))
        interpreters.destroy(one)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    for i in range(3000):
        _testmultiphase.foo(i, i)
        _testmultiphase.Example().demo(str(i))
    for t in threads:
        t.join()
    print(ends)

print("a module whose first interpreter has ended")
[SINGLE] = glob.glob(
    "/usr/lib/python3.12/lib-dynload/_testsinglephase.*.so")
for name in ("_testsinglephase", "_testsinglephase_basic_copy",
             "_testsinglephase_with_reinit", "_testsinglephase_with_state"):
    for i in range(3):
        one = interpreters.create(isolated=False)
        run(name, one, f"FILE = {SINGLE!r}" + PRELUDE.replace(
            repr(FILE), "FILE") + f"""
m = load({name!r}, True)
show(m.sum(1, i := {i}), m.int_const, m.str_const, m.look_up_self() is m)
show(type(m.error("text")), load({name!r}, True).int_const)
sys.modules.pop({name!r}, None)
show(load({name!r}, True) is m)""")
        interpreters.destroy(one)

print("memory of an object whose interpreter has ended")
ends = os.pipe()
one = interpreters.create(isolated=False)
run("make", one, f"FILE = {SINGLE!r}" + PRELUDE.replace(
    repr(FILE), "FILE") + f"""
import os
m = load("_testsinglephase_with_reinit", True)
kept = [bytearray(9) for _ in range(1000)]
os.write({ends[1]}, str(id(kept[500])).encode())""")
address = int(os.read(ends[0], 99))
others = [bytearray(9) for _ in range(5000)]
if sys.implementation.name == "bpython":
    # CPython's allocator would hand this memory out again.
    interpreters.destroy(one)
    free = ctypes.pythonapi.PyObject_Free
    free.argtypes, free.restype = [ctypes.c_void_p], None
    free(address)
print(others == [bytearray(9)] * 5000)
