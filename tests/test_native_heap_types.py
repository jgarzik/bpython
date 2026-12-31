# Which types of the native modules are heap types, which of those can be
# changed, and what follows: `__module__` in the dict, and the collector.
import gc
import importlib

MODULES = """
_asyncio _bisect _blake2 _bz2 _collections _contextvars _csv _ctypes _curses
_curses_panel _datetime _dbm _elementtree _functools _gdbm _hashlib _heapq _io
_json _locale _lsprof _lzma _md5 _multibytecodec _multiprocessing _operator
_pickle _queue _random _sha1 _sha2 _sha3 _socket _sqlite3 _sre _ssl _struct
_thread _typing _weakref _zoneinfo array audioop binascii grp itertools mmap
ossaudiodev posix pwd pyexpat resource select signal spwd termios time
unicodedata zlib
""".split()

HEAP, IMMUTABLE = 1 << 9, 1 << 8


def change(t):
    """Sets, reads and deletes an attribute of a type."""
    try:
        t.bpython_test = 1
    except TypeError as e:
        return str(e)
    value = t.bpython_test
    del t.bpython_test
    return value, hasattr(t, "bpython_test")


seen = set()
for name in MODULES:
    module = importlib.import_module(name)
    for key, t in sorted(vars(module).items()):
        if key[0:2] == "__" or not isinstance(t, type) or t in seen:
            continue
        seen.add(t)
        if name == "_ctypes" and key == "Union":
            # CPython changes this one behind the back of its method cache.
            continue
        flags = t.__flags__
        print(name, key, bool(flags & HEAP), bool(flags & IMMUTABLE),
            vars(t).get("__module__"), t.__module__, gc.is_tracked(t),
            change(t))

import _struct
import zlib

error = _struct.error
error.__module__ = "elsewhere"
print(error, error.__module__)
error.__module__ = "struct"
error.__annotations__["x"] = int
print(error.__annotations__)

# Changing a slot of a type written in C.
error.__str__ = lambda self: "changed"
print(str(error("x")), repr(error("x")))
del error.__str__
print(str(error("x")))
zlib.error.__len__ = lambda self: 5
print(len(zlib.error()))
del zlib.error.__len__
try:
    len(zlib.error())
except TypeError as e:
    print(e)
