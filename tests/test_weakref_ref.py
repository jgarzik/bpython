# weakref.ref through the _weakref module: creation, death, callbacks,
# hashing, comparison, and the module's helper functions.
import _weakref
from _weakref import ref, getweakrefcount, getweakrefs, _remove_dead_weakref


class C:
    def __init__(self, n=0):
        self.n = n

    def __eq__(self, other):
        return isinstance(other, C) and self.n == other.n

    def __hash__(self):
        return hash(self.n)


print(_weakref.ReferenceType is ref, ref.__name__, ref.__module__)
c = C(1)
r = ref(c)
print(r() is c, ref(c) is r, getweakrefcount(c), type(r) is ref)
print(r.__callback__, c.__weakref__ is r)
del c
print(r(), r.__callback__)

log = []
c = C(2)
r1 = ref(c, lambda w: log.append(("first", w() is None)))
r2 = ref(c, lambda w: log.append(("second", w is r2)))
plain = ref(c)
print(getweakrefcount(c), getweakrefs(c)[0] is plain, r1 is r2)
print([x is plain or x is r1 or x is r2 for x in getweakrefs(c)])
del c
print(log, r1(), r2(), plain(), r1.__callback__)

# A reference that is dropped first never calls back.
log = []
c = C(3)
r = ref(c, lambda w: log.append("called"))
del r
print(getweakrefcount(c))
del c
print(log)

# Hash and equality follow the object while it lives.
a = C(5)
b = C(5)
ra = ref(a)
rb = ref(b)
print(ra == rb, ra != rb, hash(ra) == hash(a), ra == ref(a), ra == 5)
d = {ra: "x"}
print(d[rb])
del a
print(ra == rb, ra == ra, ra != ra, hash(ra) == hash(b))
fresh = C(6)
rf = ref(fresh)
del fresh
try:
    hash(rf)
except TypeError as e:
    print(e)
try:
    ra < rb
except TypeError as e:
    print(e)

# What can and cannot be referred to weakly.
def func():
    pass


for obj in (func, C, {1}.__class__, frozenset((1,)), func.__code__,
            _weakref, C().__init__, len, (lambda: (yield))()):
    w = ref(obj)
    print(type(obj).__name__, w() is obj)
for obj in (1, "s", (1,), [1], {1: 2}, None, 2 ** 70, object()):
    try:
        ref(obj)
    except TypeError as e:
        print(e)


class Slotted:
    __slots__ = ("x",)


class SlottedWeak:
    __slots__ = ("x", "__weakref__")


class SubList(list):
    pass


try:
    ref(Slotted())
except TypeError as e:
    print(e)
s = SlottedWeak()
rs = ref(s)
print(rs() is s, s.__weakref__ is rs)
sl = SubList([1])
print(ref(sl)() is sl)

# Argument checking.
rc = C(10)
r = ref(rc)
for call in (lambda: ref(), lambda: ref(C(), None, 3), lambda: r(1),
             lambda: ref(C(), callback=None), lambda: r(x=1)):
    try:
        call()
    except TypeError as e:
        print(e)


# Subclasses always make a new reference and may carry attributes.
class KeyedRef(ref):
    __slots__ = ("key",)

    def __new__(cls, ob, callback, key):
        self = ref.__new__(cls, ob, callback)
        self.key = key
        return self

    def __init__(self, ob, callback, key):
        super().__init__(ob, callback)


c = C(7)
k1 = KeyedRef(c, None, "a")
k2 = KeyedRef(c, None, "b")
print(k1 is k2, k1.key, k2.key, k1() is c, isinstance(k1, ref),
      getweakrefcount(c))
print(k1 == k2, ref(c) == k1)

# repr, with addresses removed.
def shape(text):
    out = []
    for word in text.split(" "):
        out.append("ADDR" + word[word.index("x") + 13:]
                   if word.startswith("0x") else word)
    return " ".join(out)


print(shape(repr(ref(c))))
print(shape(repr(ref(func))))
dead = ref(C())
print(shape(repr(dead)))

# A callback that raises is reported, not propagated.
def bad(w):
    raise ValueError("in callback")


c = C(8)
r = ref(c, bad)
del c
print("after bad callback")

# _remove_dead_weakref
c = C(9)
table = {"live": ref(c), "dead": ref(C()), "other": 5}
_remove_dead_weakref(table, "live")
_remove_dead_weakref(table, "dead")
print(sorted(table))
try:
    _remove_dead_weakref(table, "missing")
except KeyError as e:
    print("KeyError", e)
try:
    _remove_dead_weakref(table, "other")
except TypeError as e:
    print(e)
try:
    _remove_dead_weakref([], "x")
except TypeError as e:
    print(e)

# Many objects, to grow and reuse the table.
objs = [C(i) for i in range(500)]
refs = [ref(o) for o in objs]
print(all(r() is o for r, o in zip(refs, objs)) if False else
      sum(1 for i in range(500) if refs[i]() is objs[i]))
del objs[::2]
print(sum(1 for r in refs if r() is None))
objs = None
print(sum(1 for r in refs if r() is None))
