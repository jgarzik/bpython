"""Comprehensive differential tests for the native `itertools` module,
matching CPython 3.12 behavior, types, reprs, error messages, reduce/setstate,
re-entry, subclassing, weakrefs, and GC.
"""
import gc
import itertools
import itertools as I
import sys
import _weakref


def run(label, fn):
    try:
        res = fn()
        print(label, "OK:", res)
    except BaseException as e:
        print(label, "ERR:", type(e).__name__, str(e))


def take(it, n=10):
    return list(I.islice(it, n))


def reconstruct(it):
    red = it.__reduce__()
    if len(red) == 2:
        cls, args = red
        return cls(*args)
    cls, args, state = red
    obj = cls(*args)
    if state is not None:
        obj.__setstate__(state)
    return obj


class Counted:
    def __init__(self, n, exc=None):
        self.n = n
        self.i = 0
        self.exc = exc

    def __iter__(self):
        return self

    def __next__(self):
        if self.i >= self.n:
            if self.exc is not None:
                raise self.exc
            raise StopIteration
        v = self.i
        self.i += 1
        return v


# ==== module exports & type metadata ========================================

print("=== module & types ===")
pub = sorted(n for n in I.__dict__ if not n.startswith("_"))
print("public:", pub)
print("internals:", all(hasattr(I, n) for n in ("_grouper", "_tee", "_tee_dataobject")))

sample_objs = [
    I.accumulate([1]), I.batched([1], 1), I.chain([1]), I.combinations([1], 1),
    I.combinations_with_replacement([1], 1), I.compress([1], [1]), I.count(),
    I.cycle([1]), I.dropwhile(bool, [1]), I.filterfalse(None, [1]),
    I.groupby([1]), I.islice([1], 1), I.pairwise([1]), I.permutations([1]),
    I.product([1]), I.repeat(1), I.starmap(pow, []), I.takewhile(bool, [1]),
    I.tee([1])[0], I.zip_longest([1]),
]
for o in sample_objs:
    t = type(o)
    print(t.__name__, t.__module__, iter(o) is o, isinstance(t, type),
          "__reduce__" in t.__dict__)

g0 = I.groupby("aab")
_, grp0 = next(g0)
print(type(grp0).__name__, type(grp0).__module__)
print("from_iterable:", I.chain.from_iterable.__name__)

# Immutability of types
for name in ("count", "chain", "product", "combinations", "accumulate", "batched"):
    cls = getattr(I, name)
    run("immut_set_" + name, lambda c=cls: setattr(c, "foo", 1))
    try:
        delattr(cls, "__next__")
        print("immut_del_" + name, "UNEXPECTED")
    except TypeError:
        print("immut_del_" + name, "TypeError")

# Non-subclassable internal types
for name in ("_grouper", "_tee", "_tee_dataobject"):
    cls = getattr(I, name)
    run("nosub_" + name, lambda c=cls: type("Sub", (c,), {}))

# ==== count =================================================================

print("=== count ===")
for args in [(), (5,), (5, 2), (5.0,), (10.5, 1), (10.5, 1.0), (10, 1.0),
             (-9, 0), (5, True), (True,), (1 + 2j,), (2**70, 3)]:
    c = I.count(*args)
    r0 = repr(c)
    v0 = next(c)
    print(args, r0, repr(v0), type(v0).__name__, repr(c))

print("count_kw:", take(I.count(start=3, step=4), 4))
print("count_neg:", take(I.count(step=-2), 4))

# sys.maxsize crossing into arbitrary precision
cm = I.count(sys.maxsize - 1)
print("count_max:", next(cm), next(cm), next(cm), repr(cm))

# int subclass, __index__, __float__ + __add__
class MyInt(int):
    pass


class HasIdx:
    def __index__(self):
        return 2


class HasFlt:
    def __float__(self):
        return 2.0

    def __add__(self, o):
        return "added"


print("count_i2:", repr(I.count(MyInt(3))), repr(I.count(3, MyInt(1))),
      type(next(I.count(MyInt(3)))).__name__)
c_idx = I.count(HasIdx())
print("count_idx_ok:", type(c_idx).__name__)
run("count_idx_next", lambda: next(c_idx))
cf = I.count(HasFlt(), 3)
print("count_flt:", type(next(cf)).__name__, repr(cf))

class SubCount(I.count):
    pass


print("sub_count:", repr(SubCount(3)), take(SubCount(3, 2), 3))

run("count_str1", lambda: I.count("a"))
run("count_str2", lambda: I.count(1, "b"))
run("count_kw_bad", lambda: I.count(x=1))
run("count_3args", lambda: I.count(1, 2, 3))

# ==== cycle =================================================================

print("=== cycle ===")
cy = I.cycle(Counted(3))
print("cycle_7:", [next(cy) for _ in range(7)])
print("cycle_empty:", list(I.cycle([])))
run("cycle_0", lambda: I.cycle())
run("cycle_kw", lambda: I.cycle([1], x=1))
run("cycle_noniter", lambda: I.cycle(5))

c_st = I.cycle("defg")
c_st.__setstate__((list("abc"), 0))
print("cycle_setstate:", "".join(take(c_st, 10)))
run("cycle_st_list", lambda: I.cycle("a").__setstate__([[], 0]))
run("cycle_st_tup", lambda: I.cycle("a").__setstate__((("a",), 0)))
run("cycle_st_str", lambda: I.cycle("a").__setstate__(([], "x")))

# ==== repeat ================================================================

print("=== repeat ===")
r = I.repeat("a", 3)
print("repeat_3:", repr(r), r.__length_hint__(), list(r), repr(r), r.__length_hint__())
print("repeat_neg:", repr(I.repeat("a", -5)), list(I.repeat("a", -5)))
print("repeat_kw:", list(I.repeat(object="o", times=2)))
print("repeat_inf:", repr(I.repeat(1 + 0j)), take(I.repeat(7), 4))
print("repeat_idx:", list(I.repeat("x", HasIdx())))
run("repeat_inf_hint", lambda: I.repeat(1).__length_hint__())
run("repeat_none", lambda: I.repeat(1, None))
run("repeat_str", lambda: I.repeat(1, "x"))
print("repeat_sub:", repr(type("R", (I.repeat,), {})(1, 2)))

# ==== accumulate ============================================================

print("=== accumulate ===")
print(list(I.accumulate([1, 2, 3, 4])))
print(list(I.accumulate([1, 2, 3], initial=10)))
print(list(I.accumulate([], initial=5)))
print(list(I.accumulate([])))
print(list(I.accumulate("abc")))
print(list(I.accumulate([2, 8, 9, 5], max)))
print(list(I.accumulate(iterable=[1, 2], func=pow, initial=2)))
print(list(I.accumulate([None, None], lambda a, b: None)))
run("acc_pos_init", lambda: I.accumulate([1, 2], pow, 10))
run("acc_0", lambda: I.accumulate())

# ==== batched (3.12) ========================================================

print("=== batched ===")
print("batched_3:", list(I.batched("ABCDEFG", 3)))
print("batched_exact:", list(I.batched("ABCDEF", 3)))
print("batched_1:", list(I.batched("ABC", 1)))
print("batched_big:", list(I.batched("ABC", 5000)))
print("batched_empty:", list(I.batched("", 3)))
print("batched_kw:", list(I.batched(n=2, iterable="abcd")))
print("batched_idx:", list(I.batched("abcd", HasIdx())))
src = Counted(7)
bt = I.batched(src, 3)
print("batched_lazy:", next(bt), src.i, list(bt), src.i)
run("batched_0", lambda: I.batched("a", 0))
run("batched_neg", lambda: I.batched("a", -2))
run("batched_str", lambda: I.batched("a", "x"))
run("batched_1arg", lambda: I.batched("a"))

# ==== chain & chain.from_iterable ===========================================

print("=== chain ===")
print(list(I.chain()))
print(list(I.chain([1, 2], "ab", ())))
print(list(I.chain.from_iterable([[1], [2, 3], []])))
print(take(I.chain.from_iterable(I.repeat(range(5))), 7))
run("chain_kw", lambda: I.chain([], x=1))
run("chain_fi_0", lambda: I.chain.from_iterable())
run("chain_fi_bad", lambda: I.chain.from_iterable(5))
run("chain_bad_inner", lambda: list(I.chain([1], 5, [2])))

ch = I.chain()
ch.__setstate__((iter(["ab", "cd"]), iter(["ef"])))
print("chain_setstate:", list(ch))
for bad in ((), [], 0, (1,), (iter([]), [])):
    run("chain_st_bad_" + type(bad).__name__, lambda b=bad: I.chain().__setstate__(b))

# ==== compress, dropwhile, takewhile, filterfalse, starmap ==================

print("=== compress / dropwhile / takewhile / filterfalse / starmap ===")
d_src, s_src = Counted(5), Counted(5)
print("compress:", list(I.compress("ABCDEF", [1, 0, 1, 0, 1, 1])),
      list(I.compress(data="ABC", selectors=[0, 1, 1])))
print("compress_lazy:", list(I.compress(d_src, iter([1, 0]))), d_src.i)

it_dw = Counted(5)
dw = I.dropwhile(lambda x: x < 2, it_dw)
print("dropwhile:", next(dw), it_dw.i, list(dw))
run("dw_kw", lambda: I.dropwhile(bool, [], x=1))

it_tw = Counted(5)
tw = I.takewhile(lambda x: x < 2, it_tw)
print("takewhile:", list(tw), it_tw.i, list(tw))
run("tw_1", lambda: I.takewhile(bool))

print("filterfalse:", list(I.filterfalse(None, [0, 1, "", "a", False])),
      list(I.filterfalse(bool, [0, 1, 2])),
      list(I.filterfalse(lambda x: x % 2, range(6))))
run("ff_1", lambda: I.filterfalse(None))

print("starmap:", list(I.starmap(pow, [(2, 3), [3, 2], (x for x in (2, 4))])))
run("sm_bad_item", lambda: list(I.starmap(pow, [None])))
run("sm_3", lambda: I.starmap(pow, [], 1))

# StopIteration raised from callbacks
def stop_cb(*a):
    raise StopIteration(7)


for x in (
    I.takewhile(stop_cb, [1]),
    I.dropwhile(stop_cb, [1]),
    I.filterfalse(stop_cb, [1]),
    I.starmap(stop_cb, [()]),
    I.accumulate([1, 2], stop_cb),
    I.groupby([1], stop_cb),
):
    print("cb_stop:", type(x).__name__, list(x))

# ==== islice ================================================================

print("=== islice ===")
for a in [(3,), (3, 3), (4, 1), (2, 5, 2), (0, 0), (1, 3, 50), (0, None, 3),
          (None,), (None, None, None), (3, None, 2)]:
    c = Counted(10)
    out = list(I.islice(c, *a))
    print("islice", a, out, c.i, next(c, None))

print("islice_idx:", list(I.islice("abcd", HasIdx())))
cnt = I.count()
print("islice_count:", list(I.islice(cnt, 1, 3, 50)), next(cnt))

for bad in [(-1,), (2**100,), (None, "a"), ("a",), (1.0,), (1, -1), (1, -5),
            (1, 2, 0), (1, 2, "x"), (-5, 10), (0, None, 2**100)]:
    run("islice_bad" + repr(bad), lambda b=bad: list(I.islice(range(10), *b)))
run("islice_0", lambda: I.islice())
run("islice_1", lambda: I.islice([]))
run("islice_5", lambda: I.islice([], 1, 2, 3, 4))
run("islice_kw", lambda: I.islice([], stop=1))

# ==== pairwise ==============================================================

print("=== pairwise ===")
print(list(I.pairwise("abcd")), list(I.pairwise("a")), list(I.pairwise("")))
src_p = Counted(5)
pw = I.pairwise(src_p)
print("pw_lazy:", next(pw), src_p.i)
run("pw_0", lambda: I.pairwise())
run("pw_kw", lambda: I.pairwise(iterable=[]))

# pairwise re-entry
def check_pw_reenter(reenter_at, n):
    class Re:
        count = 0

        def __iter__(self):
            return self

        def __next__(self):
            self.count += 1
            if self.count in reenter_at:
                return next(it)
            return [self.count]

    it = I.pairwise(Re())
    print("pw_reenter", sorted(reenter_at), [next(it) for _ in range(n)])


check_pw_reenter({1}, 2)
check_pw_reenter({2}, 3)
check_pw_reenter({1, 4}, 3)

# ==== groupby & _grouper ====================================================

print("=== groupby ===")
calls = []


def gkey(x):
    calls.append(x)
    return x // 10


gb = I.groupby([1, 2, 11, 12, 13, 21], gkey)
k1, g1 = next(gb)
print("gb1:", k1, next(g1), calls)
k2, g2 = next(gb)
print("gb2:", k2, list(g1), list(g2), calls)
print("gb_rest:", [(k, list(g)) for k, g in gb], calls)
print("gb_empty:", list(I.groupby([])), list(I.groupby([], key=id)))
print("gb_str:", [(k, list(g)) for k, g in I.groupby("AAABBCCDA")])


class AlwaysEq:
    def __init__(self, v):
        self.v = v

    def __eq__(self, other):
        return True


print("gb_alwayseq:", [len(list(g)) for k, g in I.groupby([1, 2, 3], AlwaysEq)])
run("grouper_bad1", lambda: I._grouper(1, 2))
run("grouper_1", lambda: I._grouper(I.groupby("a")))

# ==== tee, _tee, _tee_dataobject ============================================

print("=== tee ===")
src_t = Counted(200)
a, b = I.tee(src_t)
print("tee_lazy:", [next(a) for _ in range(3)], src_t.i, next(b), src_t.i)
print("tee_drain:", len(list(a)), src_t.i, len(list(b)))

a, b = I.tee("abc")
c, d = I.tee(a)
e = b.__copy__()
print("tee_copy:", type(c) is type(a), list(b), list(e), list(c), list(d))

# Spanning many LINKCELLS (57) blocks
a, b = I.tee(range(2000), 3)[:2]
print("tee_2000:", next(a), list(I.islice(b, 1998, None)), next(a))

# tee n=0, 1, 3 and errors
print("tee_0:", I.tee([1], 0), I.tee(5, 0))
print("tee_3:", [list(x) for x in I.tee("ab", 3)])
run("tee_neg", lambda: I.tee([], -1))
run("tee_str", lambda: I.tee([], "x"))
run("tee_kw", lambda: I.tee([1], n=2))

# _tee and _tee_dataobject direct construction
print("_tee_direct:", list(I._tee("def")))
run("_tee_0", lambda: I._tee())
run("_tee_bad", lambda: I._tee(10))

D = I._tee_dataobject
print("tdo_ok:", type(D(iter([1]), [1, 2], None)).__name__)
print("tdo_chain:", type(D(iter([1]), [0] * 57, D(iter([1]), [3], None))).__name__)
for bad in [
    (iter([1]), [1], 5),
    (iter([1]), [0] * 57, 5),
    (iter([1]), [0] * 58, None),
    (iter([1]), (), None),
]:
    run("tdo_bad", lambda b=bad: D(*b))

# tee re-entry guard
class ReenterTee:
    first = True

    def __iter__(self):
        return self

    def __next__(self):
        f = self.first
        self.first = False
        if f:
            return next(tb)
        return 99


ta, tb = I.tee(ReenterTee())
run("tee_reenter", lambda: next(ta))

# weakref on _tee
wa, wb = I.tee(range(10))
wp = _weakref.proxy(wa)
print("tee_weak:", wp.__class__ is type(wb))
del wa
gc.collect()
run("tee_weak_dead", lambda: wp.__class__)

# ==== zip_longest ===========================================================

print("=== zip_longest ===")
print(list(I.zip_longest()))
print(list(I.zip_longest("ab", [1, 2, 3])))
print(list(I.zip_longest("ab", [1], fillvalue="-")))
print(list(I.zip_longest("abc", "x", [], fillvalue=0)))
a, b = Counted(2), Counted(5)
zl = I.zip_longest(a, b)
print("zl_lazy:", next(zl), next(zl), next(zl), a.i, b.i)
run("zl_badkw", lambda: I.zip_longest("a", fv=1))
run("zl_2kw", lambda: I.zip_longest("a", fillvalue=1, x=2))

# ==== combinatorics: product, permutations, combinations, cwr ===============

print("=== combinatorics ===")
print("prod:", list(I.product("ab", range(2))))
print("prod_empty_args:", list(I.product()))
print("prod_empty_pool:", list(I.product("ab", "")))
print("prod_rep0:", list(I.product("ab", repeat=0)), list(I.product(123, repeat=0)))
print("prod_rep3:", list(I.product("ab", repeat=3)))
print("prod_len:", len(list(I.product(range(4), repeat=4))))
run("prod_neg", lambda: I.product("a", repeat=-1))
run("prod_ovf", lambda: I.product("a", repeat=2**62))
run("prod_kw1", lambda: I.product("a", x=1))
run("prod_kw2", lambda: I.product("a", repeat=1, x=2))

print("perm_all:", list(I.permutations("abc")))
print("perm_2:", list(I.permutations("abc", 2)))
print("perm_none:", list(I.permutations("ab", None)))
print("perm_0:", list(I.permutations("abc", 0)), list(I.permutations("", 0)))
print("perm_gt:", list(I.permutations("ab", 5)))
run("perm_neg", lambda: I.permutations("abc", -1))
run("perm_str", lambda: I.permutations("abc", "s"))
run("perm_idx", lambda: I.permutations("abc", HasIdx()))

print("comb:", list(I.combinations("ABCD", 2)))
print("comb_0:", list(I.combinations("abc", 0)), list(I.combinations("", 0)))
print("comb_gt:", list(I.combinations("ab", 5)))
print("comb_idx:", list(I.combinations("abc", HasIdx())))
print("comb_kw:", list(I.combinations(r=2, iterable="abc")))
run("comb_neg", lambda: I.combinations("abc", -2))
run("comb_str", lambda: I.combinations("abc", "x"))

print("cwr:", list(I.combinations_with_replacement("ABC", 2)))
print("cwr_empty:", list(I.combinations_with_replacement("", 2)),
      list(I.combinations_with_replacement("", 0)))
print("cwr_idx:", list(I.combinations_with_replacement("ab", HasIdx())))
run("cwr_neg", lambda: I.combinations_with_replacement("abc", -2))

# ==== reduce / setstate round-trips =========================================

print("=== reduce/setstate round-trips ===")
def below3(x):
    return x < 3


roundtrip_cases = [
    ("accumulate", lambda: I.accumulate(range(6))),
    ("accumulate_init", lambda: I.accumulate(range(4), initial=7)),
    ("accumulate_none", lambda: I.accumulate([None, None, None], lambda a, b: a is b)),
    ("chain", lambda: I.chain("abc", "de")),
    ("combinations", lambda: I.combinations(range(4), 2)),
    ("cwr", lambda: I.combinations_with_replacement("ab", 2)),
    ("compress", lambda: I.compress("ABCDEF", [1, 0, 1, 0, 1, 1])),
    ("count", lambda: I.count(3, 2)),
    ("count_fast", lambda: I.count(3)),
    ("cycle", lambda: I.cycle("abc")),
    ("dropwhile", lambda: I.dropwhile(below3, range(6))),
    ("filterfalse", lambda: I.filterfalse(None, [0, 1, 0, 2])),
    ("islice", lambda: I.islice(range(20), 2, 15, 3)),
    ("permutations", lambda: I.permutations(range(3), 2)),
    ("product", lambda: I.product("ab", range(2))),
    ("repeat", lambda: I.repeat("x", 4)),
    ("repeat_inf", lambda: I.repeat("z")),
    ("starmap", lambda: I.starmap(pow, [(2, 3), (3, 2)])),
    ("takewhile", lambda: I.takewhile(below3, range(6))),
    ("tee", lambda: I.tee("abcdef")[0]),
    ("zip_longest", lambda: I.zip_longest("ab", "wxyz", fillvalue="-")),
]
for name, mk in roundtrip_cases:
    for adv in (0, 1, 4):
        it = mk()
        for _ in range(adv):
            next(it, None)
        it2 = reconstruct(it)
        print("rt", name, adv, take(it2, 6))

# groupby & _grouper reduce/setstate
gb = I.groupby("aabbc")
k, g = next(gb)
print("rt_grp_active:", next(g), list(reconstruct(g)))
k2, g2 = next(gb)
print("rt_grp_stale:", list(reconstruct(g)))
print("rt_gb:", [(k, list(v)) for k, v in reconstruct(gb)])

# cycle reduce after exhaustion with non-zero index
cy_ex = I.cycle([1, 2, 3])
for _ in range(4):
    next(cy_ex)
print("rt_cycle_after:", take(reconstruct(cy_ex), 6))

# ==== error propagation across iterators ====================================

print("=== error propagation ===")
err = ZeroDivisionError("z")
for x in (
    I.islice(Counted(2, err), 1, None),
    I.pairwise(Counted(2, err)),
    I.batched(Counted(2, err), 2),
    I.zip_longest(Counted(2, err), Counted(1)),
    I.compress(Counted(2, err), Counted(3)),
    I.chain(Counted(1, err), [9]),
    I.cycle(Counted(1, err)),
    I.accumulate(Counted(1, err)),
):
    out = []
    for _ in range(5):
        try:
            out.append(next(x))
        except StopIteration:
            out.append("STOP")
        except Exception as e:
            out.append(type(e).__name__)
    print("err_prop", type(x).__name__, out)

# ==== subclassing & slots & weakref =========================================

print("=== subclassing ===")
for cls, args, has_init_kw in [
    (I.repeat, (1, 2), False),
    (I.filterfalse, (None, [0, 1]), True),
    (I.chain, ([1, 2], [3, 4]), True),
    (I.starmap, (pow, ((2, 3), (3, 2))), True),
    (I.islice, ([1, 2, 3, 4], 1, 3), True),
    (I.takewhile, (bool, [2, 3, 0]), True),
    (I.dropwhile, (bool, [2, 0, 4]), True),
    (I.cycle, ([1, 2],), True),
    (I.compress, ("ABC", [1, 0, 1]), False),
    (I.pairwise, ("abc",), True),
]:
    class Plain(cls):
        pass

    u = Plain(*args)
    ok_kw = False
    try:
        Plain(*args, newarg=3)
        ok_kw = True
    except TypeError:
        pass
    print("sub", cls.__name__, type(u) is Plain, take(u, 3), ok_kw)
    if has_init_kw:
        class WithInit(cls):
            def __init__(self, *a, newarg=None):
                self.newarg = newarg

        u2 = WithInit(*args, newarg=3)
        print("sub_init", cls.__name__, take(u2, 3), u2.newarg)

# ==== GC cycle collection across itertools ==================================

print("=== gc cycles ===")
def collects(make):
    gc.collect()
    make()
    return gc.collect() > 0


for label, fn in [
    ("chain", lambda a: I.chain(a, a)),
    ("cycle", lambda a: I.cycle(a)),
    ("repeat", lambda a: I.repeat(a)),
    ("accumulate", lambda a: I.accumulate(a)),
    ("batched", lambda a: I.batched(a, 2)),
    ("compress", lambda a: I.compress(a, a)),
    ("dropwhile", lambda a: I.dropwhile(bool, a)),
    ("filterfalse", lambda a: I.filterfalse(None, a)),
    ("groupby", lambda a: I.groupby(a)),
    ("islice", lambda a: I.islice(a, 2)),
    ("pairwise", lambda a: I.pairwise(a)),
    ("starmap", lambda a: I.starmap(pow, a)),
    ("takewhile", lambda a: I.takewhile(bool, a)),
    ("tee", lambda a: I.tee(a)[0]),
    ("zip_longest", lambda a: I.zip_longest(a, fillvalue=a)),
    ("product", lambda a: I.product(a)),
    ("permutations", lambda a: I.permutations(a)),
    ("combinations", lambda a: I.combinations(a, 1)),
    ("cwr", lambda a: I.combinations_with_replacement(a, 1)),
]:
    print("gc_" + label, collects(lambda f=fn: (a := [], a.append(f(a)))))

print("DONE")
