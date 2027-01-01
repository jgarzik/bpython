"""The size, the offsets and the flags of types from C, their metaclasses, and
objects that come back to life while C code ends them."""
import copy
import gc
import pickle
import warnings
import weakref
from ctypes import POINTER, PYFUNCTYPE, c_int, c_void_p, cast

from c_types import (BASETYPE, IMMUTABLE, NULL, MemberDef, Spec, api, attempt,
                     from_bases, from_spec, o, p, spec, table)

HEADER = 16
LONG, OBJECT_EX, SSIZE = 2, 16, 19
READONLY, RELATIVE = 1, 8

warnings.simplefilter("always")


def warned(f, *args):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        attempt(f, *args)
    for c in caught:
        print("    ", c.category.__name__, c.message)


def layout(cls):
    print(cls.__name__, hex(cls.__flags__), cls.__basicsize__,
          cls.__itemsize__, cls.__dictoffset__, cls.__weakrefoffset__,
          sorted(vars(cls)))


print("sizes")
attempt(from_spec, spec("mod.Small", 8))
attempt(from_bases, spec("mod.Small", 24), Exception)
for base in object, Exception, set, dict:
    for size in 0, -1, -8, -17:
        cls = from_bases(spec("mod.Sized", size), base)
        print(base.__name__, size, cls.__basicsize__ - base.__basicsize__)
attempt(from_bases, spec("mod.Sized", -8), int)
attempt(from_bases, spec("mod.Sized", -8), tuple)
relative = [(b"first", LONG, 0, RELATIVE, None),
            (b"second", LONG, 8, RELATIVE, None)]
Behind = from_bases(spec("mod.Behind", -16, tp_members=table(
    MemberDef, relative)), Exception)
v = Behind("text")
v.first, v.second = 1, 2
print(v.first, v.second, v.args, repr(v), v.__cause__)
for size, offset in (16, 0), (-8, 8), (-8, -1):
    attempt(from_spec, spec("mod.Bad", size, tp_members=table(
        MemberDef, [(b"m", LONG, offset, RELATIVE, None)])))

print("flags")


class Python:
    pass


class Slotted:
    __slots__ = "a"


for flags in (0, 1 << 3, 1 << 4, 3 << 3, 1 << 5, 1 << 6, 1 << 17, 1 << 23,
              BASETYPE):
    layout(from_spec(spec("mod.Flags", flags=flags)))
for base in Python, Slotted, Exception, set, list, dict, str, int:
    cls = from_bases(spec("mod.From_" + base.__name__), base)
    layout(cls)

    class Sub(cls):
        pass

    layout(Sub)

print("offsets in the struct")
Offsets = from_spec(spec("mod.Offsets", HEADER + 24, tp_members=table(
    MemberDef, [(b"__dictoffset__", SSIZE, HEADER, READONLY, None),
                (b"__weaklistoffset__", SSIZE, HEADER + 8, READONLY, None),
                (b"number", LONG, HEADER + 16, 0, None)])))
layout(Offsets)
v = Offsets()
v.number, v.other = 5, 6
print(v.number, v.other, weakref.ref(v)() is v)
Tail = from_spec(spec("mod.Tail", HEADER + 8, tp_members=table(
    MemberDef, [(b"__weaklistoffset__", SSIZE, HEADER, READONLY, None)])))


class Mixed(Tail, Python):
    pass


print(Mixed.__mro__, weakref.ref(Mixed())())

print("metaclasses")


class Meta(type):
    pass


class Strict(type):
    def __new__(*args):
        return type.__new__(*args)


class WithMeta(metaclass=Meta):
    pass


class WithStrict(metaclass=Strict):
    pass


from_meta = api("PyType_FromMetaclass", o, o, o, POINTER(Spec), o)
print(type(from_bases(spec("mod.Made"), WithMeta)))
warned(from_bases, spec("mod.Made"), WithStrict)
warned(from_meta, Strict, NULL, spec("mod.Made"), object)
warned(lambda: type(from_meta(Meta, NULL, spec("mod.Made"), NULL)))
warned(from_meta, int, NULL, spec("mod.Made"), object)
warned(from_bases, spec("mod.Made", flags=IMMUTABLE), Python)
warned(from_bases, spec("mod.Made", flags=IMMUTABLE), int)

print("bases that differ")
A = from_spec(spec("mod.A", HEADER + 8))
B = from_spec(spec("mod.B"))
attempt(type, "Mixed", (A, B), {})
attempt(type, "Mixed", (B, A), {})
attempt(type, "Mixed", (A, set), {})


class C(B):
    pass


C.__bases__ = (B,)
class D(A):
    pass


class E(D):
    __slots__ = "slot"


Same = from_spec(spec("mod.Same", HEADER + 8))
attempt(setattr, D, "__bases__", (Same,))
attempt(setattr, D, "__bases__", (Python,))
attempt(setattr, C, "__bases__", (Python,))
attempt(setattr, C(), "__class__", Python)
attempt(setattr, Python, "__bases__", (list,))

print("copies")
Bare = from_spec(spec("__main__.Bare"))


class Heir(Bare):
    pass


class Told(A):
    def __getstate__(self):
        return {"told": 1}


for v in A(), D(), E(), Bare(), Heir(), Told(), Offsets():
    for protocol in 0, 2:
        attempt(lambda: len(pickle.dumps(v, protocol)) > 0)
    attempt(lambda: type(copy.copy(v)))
B.__name__ = "Renamed"
print(B.__name__, B.__qualname__)
attempt(setattr, B(), "x", 1)

print("memory from the API")
new = api("_PyObject_New", o, o)
new_gc = api("_PyObject_GC_New", o, o)
Slot = from_spec(spec("mod.Slot", HEADER + 8, tp_members=table(
    MemberDef, [(b"item", OBJECT_EX, HEADER, 0, None)])))
v = Slot()
v.item = [1]
print(v.item, type(new(Slot)))


class Collected(Slot):
    pass


track = api("PyObject_GC_Track", None, o)
tracked = api("PyObject_GC_IsTracked", c_int, o)
v = Collected()
v.itself = v
gone = weakref.ref(v)
print(tracked(v), gc.is_tracked(v), tracked(5))
del v
gc.collect()
print(gone())

print("coming back")
finalize_last = api("PyObject_CallFinalizerFromDealloc", c_int, p)
drop = api("Py_DecRef", None, p)
kept, chances = [], [1, 1]


@PYFUNCTYPE(None, o)
def rise(self):
    print("  finalize", len(chances))
    if chances:
        chances.pop()
        kept.append(self)


@PYFUNCTYPE(None, p)
def end(self):
    if finalize_last(self):
        print("  lives")
        return
    print("  ends")
    cls = cast(self, POINTER(c_void_p))[1]
    PYFUNCTYPE(None, p)(cast(cls, POINTER(c_void_p))[40])(self)     # tp_free
    drop(cls)


Phoenix = from_spec(spec("mod.Phoenix", tp_dealloc=end, tp_finalize=rise))
v = Phoenix()
del v
print(len(kept), type(kept[0]))
kept.clear()
print(len(kept))
kept.clear()
print(len(kept))
