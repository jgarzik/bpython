"""Assignment to `__class__` and `__bases__` needs types whose instances have
the same C struct."""


def attempt(f, *args):
    try:
        print("->", f(*args))
    except Exception as e:
        print(type(e).__name__, e)


class Empty:
    __slots__ = ()


class Plain:
    pass


class Plain2:
    pass


class SlotA:
    __slots__ = "a",


class SlotA2:
    __slots__ = "a",


class SlotB:
    __slots__ = "b",


class Weak:
    __slots__ = "__weakref__",


class Dict:
    __slots__ = "__dict__",


class List(list):
    pass


class BareList(list):
    __slots__ = ()


class BareTuple(tuple):
    __slots__ = ()


class Tuple(tuple):
    pass


class Int(int):
    pass


class Error(Exception):
    pass


CLASSES = [Empty, Plain, Plain2, SlotA, SlotA2, SlotB, Weak, Dict, List,
           BareList, BareTuple, Tuple, Int, Error]
STATIC = [object, list, int, tuple, dict, str, Exception, type, bytes, set]

for old in CLASSES:
    for new in CLASSES:
        print(old.__name__, new.__name__, end=" ")
        attempt(setattr, old(), "__class__", new)

for old in CLASSES:
    for new in CLASSES + STATIC:
        class Child(old):
            pass

        print(old.__name__, new.__name__, end=" ")
        attempt(setattr, Child, "__bases__", (new,))
