"""Differential tests for built-in iterator types:
enumerate, zip, map, filter, and reversed.
"""
import gc
import sys


def run(label, fn):
    try:
        res = fn()
        print(label, "OK:", res)
    except BaseException as e:
        print(label, "ERR:", type(e).__name__, str(e))


def reconstruct(it):
    red = it.__reduce__()
    if len(red) == 2:
        cls, args = red
        return cls(*args)
    cls, args, state = red
    obj = cls(*args)
    obj.__setstate__(state)
    return obj


# ==== enumerate =============================================================

print("=== enumerate ===")
print(list(enumerate("abc")))
print(list(enumerate("abc", 5)))
print(list(enumerate("abc", start=-3)))
print(list(enumerate(iterable="xy", start=10)))
print(list(enumerate(start=2, iterable="pq")))
print(list(enumerate([])))

# Large / arbitrary precision start values & SmallInt -> bigint promotion
big = sys.maxsize + 1
print(list(enumerate("abc", start=big)))
print(list(enumerate("abc", sys.maxsize - 1)))
huge = 10**40
print(list(enumerate("xy", start=huge)))
print(list(enumerate("xy", start=-huge)))
edge = (1 << 49) - 2
print(list(enumerate("abcd", start=edge)))

# __index__ and int subclass produce exact int
class MyInt(int):
    pass


class MyIdx:
    def __init__(self, v):
        self.v = v

    def __index__(self):
        return self.v


r1 = list(enumerate("a", MyInt(5)))
r2 = list(enumerate("a", MyIdx(huge)))
print(r1, type(r1[0][0]) is int, r2, type(r2[0][0]) is int)

# __iter__ / __next__ / __reduce__
e = enumerate("abcd", start=10)
print(iter(e) is e, e.__iter__() is e, next(e), e.__next__())
e2 = reconstruct(e)
print("reconstruct:", list(e2))

e_big = enumerate("pqr", start=huge)
print(next(e_big), list(reconstruct(e_big)))

# Errors
run("enum_0", lambda: enumerate())
run("enum_3", lambda: enumerate("a", 1, 2))
run("enum_kw", lambda: enumerate("a", foo=1))
run("enum_noniter", lambda: enumerate(42))
run("enum_badstart", lambda: enumerate("a", "x"))

# Subclassing
class MyEnum(enumerate):
    pass


me = MyEnum("ab", start=7)
me.tag = "ok"
print(type(me) is MyEnum, isinstance(me, enumerate), me.tag, list(me))

# ==== zip ===================================================================

print("=== zip ===")
print(list(zip()))
print(list(zip([1, 2, 3])))
print(list(zip([1, 2, 3], "abc")))
print(list(zip([1, 2], "abcd")))
print(list(zip([1, 2, 3], "ab", [10, 20, 30])))
print(list(zip(strict=True)))
print(list(zip([1, 2], strict=True)))
print(list(zip([1, 2], "ab", strict=True)))
print(list(zip([1, 2], "ab", strict=False)))

# strict=True exact error messages
for label, args in [
    ("2_shorter_1", ([1, 2, 3], [1, 2])),
    ("2_longer_1", ([1, 2], [1, 2, 3])),
    ("3_shorter_12", ([1, 2, 3], [1, 2, 3], [1, 2])),
    ("2_longer_1_of3", ([1, 2], [1, 2, 3], [1, 2, 3])),
    ("2_shorter_1_of3", ([1, 2, 3], [1, 2], [1, 2, 3])),
    ("4_shorter_13", ([1, 2, 3], [1, 2, 3], [1, 2, 3], [1, 2])),
    ("3_shorter_12_of4", ([1, 2, 3], [1, 2, 3], [1, 2], [1, 2, 3])),
    ("empty_second", ([1], [])),
    ("empty_first", ([], [1])),
]:
    run("zip_strict_" + label, lambda a=args: list(zip(*a, strict=True)))

# Non-StopIteration error propagation under strict=True
def failing_gen():
    yield 1
    raise RuntimeError("boom")


run("zip_strict_err", lambda: list(zip(failing_gen(), [1, 2], strict=True)))
run("zip_strict_err2", lambda: list(zip([1], failing_gen(), strict=True)))

# Keyword errors
run("zip_badkw", lambda: zip([1], x=1))
run("zip_2kw", lambda: zip([1], strict=True, x=1))
run("zip_noniter", lambda: zip([1], 5))

# __reduce__ and __setstate__
z = zip([1, 2, 3], "abc", strict=True)
print(iter(z) is z, next(z))
z2 = reconstruct(z)
print("zip_reconstruct:", list(z2))

z3 = zip([1, 2], "abc")
z3.__setstate__(True)
run("zip_setstate_strict", lambda: list(z3))

class MyZip(zip):
    pass


mz = MyZip([1, 2], "xy", strict=True)
print(type(mz) is MyZip, list(mz))

# ==== map ===================================================================

print("=== map ===")
print(list(map(str, [1, 2, 3])))
print(list(map(lambda x, y: x + y, [1, 2, 3], [10, 20])))
print(list(map(lambda a, b, c: (a, b, c), "ab", [1, 2, 3], (9, 8))))
print(list(map(max, [1, 5, 3], [4, 2, 6])))
print(list(map(str, [])))

# StopIteration raised inside callback ends iteration
def stopper(x):
    if x == 2:
        raise StopIteration
    return x * 10


print("map_stop:", list(map(stopper, range(5))))
print("map_next:", tuple(map(next, [iter("a"), iter("")])))

# Errors
run("map_0", lambda: map())
run("map_1", lambda: map(str))
run("map_kw", lambda: map(str, [1], x=1))
run("map_noniter", lambda: map(str, 5))
run("map_notcall", lambda: list(map(5, [1])))

# __reduce__
m = map(pow, [2, 3, 4], [3, 2, 1])
print(iter(m) is m, next(m))
print("map_reconstruct:", list(reconstruct(m)))

# Subclass with __init__ accepting kwargs
class InitMap(map):
    def __init__(self, *a, tag=None):
        self.tag = tag


im = InitMap(str, [1, 2], tag="hi")
print(type(im) is InitMap, im.tag, list(im))

# ==== filter ================================================================

print("=== filter ===")
print(list(filter(None, [0, 1, "", "a", [], [0], False, True, None])))
print(list(filter(bool, [0, 1, "", "a", [], [0], False, True, None])))
print(list(filter(lambda x: x % 2 == 0, range(8))))
print(list(filter(None, [])))

# StopIteration from predicate ends iteration
def fstop(x):
    if x == 3:
        raise StopIteration
    return x % 2 == 1


print("filter_stop:", list(filter(fstop, range(6))))

# Errors
run("filter_0", lambda: filter())
run("filter_1", lambda: filter(None))
run("filter_3", lambda: filter(None, [1], [2]))
run("filter_kw", lambda: filter(None, [1], x=1))
run("filter_noniter", lambda: filter(None, 5))
run("filter_notcall", lambda: list(filter(5, [1])))

# __reduce__
fl = filter(bool, [0, 1, 0, 2, 3])
print(iter(fl) is fl, next(fl))
print("filter_reconstruct:", list(reconstruct(fl)))

class InitFilter(filter):
    def __init__(self, *a, tag=None):
        self.tag = tag


ifl = InitFilter(None, [0, 1, 2], tag="f")
print(type(ifl) is InitFilter, ifl.tag, list(ifl))

# ==== reversed ==============================================================

print("=== reversed ===")
print(list(reversed([1, 2, 3])))
print(list(reversed((1, 2, 3))))
print(list(reversed("abcd")))
print(list(reversed(b"xyz")))
print(list(reversed(bytearray(b"123"))))
print(list(reversed(range(5))))
print(list(reversed({"a": 1, "b": 2, "c": 3})))


class CustomRev:
    def __reversed__(self):
        return iter([9, 8, 7])


print("custom_rev:", list(reversed(CustomRev())))


class DisabledRev:
    __reversed__ = None

    def __len__(self):
        return 2

    def __getitem__(self, i):
        return i


run("disabled_rev", lambda: reversed(DisabledRev()))


class CustomSeq:
    def __init__(self, data):
        self.data = data

    def __len__(self):
        return len(self.data)

    def __getitem__(self, i):
        return self.data[i]


r = reversed(CustomSeq([10, 20, 30, 40]))
print(iter(r) is r, r.__length_hint__(), next(r), r.__length_hint__())
r2 = reconstruct(r)
print("rev_reconstruct:", list(r2))
r.__setstate__(1)
print("rev_setstate:", list(r), r.__length_hint__())
print("rev_exhausted_reconstruct:", list(reconstruct(r)))

# Shrinking sequence
cs = CustomSeq([1, 2, 3, 4])
rs = reversed(cs)
print(next(rs), rs.__length_hint__())
cs.data = [1]
print("shrunk_hint:", rs.__length_hint__())

# Errors
run("rev_0", lambda: reversed())
run("rev_2", lambda: reversed([1], [2]))
run("rev_kw", lambda: reversed([1], x=1))
run("rev_int", lambda: reversed(5))
run("rev_set", lambda: reversed({1, 2}))

# ==== GC cycles =============================================================

print("=== gc cycles ===")
def collects(make):
    gc.collect()
    make()
    return gc.collect() > 0


print("gc_enum:", collects(lambda: (a := [], a.append(enumerate(a)))))
print("gc_zip:", collects(lambda: (a := [], a.append(zip(a, a)))))
print("gc_map:", collects(lambda: (a := [], a.append(map(str, a)))))
print("gc_filter:", collects(lambda: (a := [], a.append(filter(None, a)))))
print("gc_rev:", collects(lambda: (a := [], a.append(reversed(a)))))


def func_cycle(wrap):
    held = []

    def f(x):
        return held

    held.append(wrap(f))


print("gc_map_fn:", collects(lambda: func_cycle(lambda f: map(f, []))))
print("gc_filter_fn:", collects(lambda: func_cycle(lambda f: filter(f, []))))
print("DONE")
