"""What pickle refuses, and how it says so."""
import collections
import contextvars
import hashlib
import itertools
import pickle
import re
import struct
import sys
import threading
import types
import weakref
import zlib


def attempt(name, f, *args):
    try:
        f(*args)
        print(name, "ok")
    except Exception as e:
        message = re.sub(" at 0x[0-9a-f]+", "", str(e))
        if (sys.implementation.name == "cpython"
                and sys.version_info < (3, 12, 5)):
            message = message.replace(
                "Can't pickle local object", "Can't get local object"
            )
        print(name, type(e).__name__, message)


def make_local():
    def inner():
        pass

    class Inner:
        pass
    return inner, Inner


class Replaced:
    pass


old = Replaced


class Replaced:
    pass


def moved():
    pass


print("by name")
for protocol in 0, 2, 4:
    for v in (*make_local(), make_local()[1](), lambda: 0, old, old(),
              types.ModuleType, types.GeneratorType):
        attempt(protocol, pickle.dumps, v, protocol)
    moved.__module__ = "no_such_module"
    attempt(protocol, pickle.dumps, moved, protocol)
    moved.__module__ = "__main__"
    for name in "no.where", "a.<locals>.b", "<locals>":
        moved.__qualname__ = name
        attempt(protocol, pickle.dumps, moved, protocol)
    moved.__qualname__ = "a.<locals>.b'c"
    attempt(protocol, pickle.dumps, moved, protocol)
    moved.__qualname__ = "moved"


class Slots:
    __slots__ = "a", "__weakref__"


class Told(property):
    def __getstate__(self):
        return {"told": 1}


def derived(base, *args, **attrs):
    return type("Derived", (base,), attrs)(*args)


print("by state")
for v in (threading.Lock(), threading.RLock(), re.match("a", "a"),
          weakref.ref(old), struct.Struct("i"), hashlib.md5(),
          zlib.compressobj(), contextvars.ContextVar("v"), types.CellType(1),
          contextvars.copy_context(), old.__dict__, moved.__code__,
          memoryview(b""), sys._getframe(), (i for i in ()), sys, {}.keys(),
          property(), staticmethod(moved), super(Slots), Slots(), Told(),
          collections.deque(), object(), types.SimpleNamespace(a=1),
          derived(list, __slots__=()), derived(tuple, __slots__=()),
          derived(dict), derived(property), derived(collections.deque),
          derived(types.ModuleType, "m"), derived(ValueError)):
    attempt(type(v).__name__, v.__reduce_ex__, 2)
