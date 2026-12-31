"""What types tell about the structs of their instances: sizes, offsets and
flags, which come from CPython's C code."""
import collections
import enum
import functools
import io
import itertools
import os
import sys
import types

VALID_VERSION_TAG = 1 << 19


def show(cls):
    print(cls.__qualname__, cls.__basicsize__, cls.__itemsize__,
          cls.__dictoffset__, cls.__weakrefoffset__,
          hex(cls.__flags__ & ~VALID_VERSION_TAG))


def make(name, *bases, **ns):
    return type(name, bases, ns)


print("built-in")
for cls in (object, type, int, bool, float, complex, str, bytes, bytearray,
            tuple, list, dict, set, frozenset, slice, range, property, super,
            staticmethod, memoryview, BaseException, KeyError, OSError,
            ExceptionGroup, types.FunctionType, types.CodeType,
            types.GeneratorType, types.ModuleType, collections.deque,
            collections.OrderedDict, functools.partial, io.StringIO,
            itertools.chain):
    show(cls)

print("classes")
A = make("A")
Slots = make("Slots", __slots__=("a", "b"))
Dynamic = make("Dynamic", Slots)
Weak = make("Weak", Slots, __slots__=("c", "__weakref__"))
for cls in A, make("Below", A), Slots, Dynamic, Weak, make("Under", Weak):
    show(cls)
for base in (int, str, bytes, tuple, list, dict, set, float, type, Exception,
             ExceptionGroup, types.ModuleType, functools.partial,
             collections.deque, io.StringIO):
    show(make("Sub", base))
    if not base.__itemsize__:
        show(make("SubSlots", base, __slots__=("x", "y")))
    else:
        show(make("SubEmpty", base, __slots__=()))


class Color(enum.Enum):
    RED = 1


show(Color)
show(collections.namedtuple("Point", "x y"))
show(os.stat_result)
print(make("Big", int)(5).__sizeof__(), (2**70).__sizeof__())
