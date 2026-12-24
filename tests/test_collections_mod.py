import _collections
import _weakref
import gc
from _collections import (
    deque,
    defaultdict,
    _deque_iterator,
    _deque_reverse_iterator,
    _tuplegetter,
    _count_elements,
)


def check_err(label, fn):
    try:
        r = fn()
        print("NOERR", label, repr(r))
    except BaseException as e:
        print("ERR", label, type(e).__name__, str(e))


# ---- Module and type metadata ----------------------------------------------

for cls in (deque, defaultdict, _deque_iterator, _deque_reverse_iterator,
            _tuplegetter):
    print("TYPE", cls, cls.__module__, cls.__name__, cls.__qualname__)

print("SUBCLASS", issubclass(defaultdict, dict), issubclass(deque, object))
print("CLASS_GETITEM", hasattr(deque, "__class_getitem__"),
      hasattr(defaultdict, "__class_getitem__"))
print("HASH_NONE", deque.__hash__, defaultdict.__hash__)

# ---- deque: construction and maxlen ----------------------------------------

print("DQ_EMPTY", deque(), len(deque()), bool(deque()), deque().maxlen)
print("DQ_ITER", deque([1, 2, 3]), len(deque([1, 2, 3])), bool(deque([1])))
print("DQ_GEN", deque(x * 2 for x in range(4)))
print("DQ_ML", deque([1, 2, 3, 4, 5], 3), deque([1, 2, 3, 4, 5], 3).maxlen)
print("DQ_ML0", deque([1, 2, 3], 0), deque([1, 2, 3], 0).maxlen)
print("DQ_KW", deque(iterable=(10, 20, 30), maxlen=2))
print("DQ_ML_NONE", deque(maxlen=None), deque(maxlen=None).maxlen)

# Re-init clears and updates maxlen
d = deque([1, 2, 3], 5)
d.__init__([7, 8, 9, 10], 2)
print("DQ_REINIT", d, d.maxlen)
d.__init__()
print("DQ_REINIT_EMPTY", d, d.maxlen)

check_err("dq_3args", lambda: deque(1, 2, 3))
check_err("dq_badkw", lambda: deque(foo=1))
check_err("dq_negml", lambda: deque([], -1))
check_err("dq_strml", lambda: deque([], "a"))
check_err("dq_fltml", lambda: deque([], 2.5))
check_err("dq_bigml", lambda: deque([], 10**40))
check_err("dq_noniter", lambda: deque(42))


class Idx:
    def __init__(self, v):
        self.v = v

    def __index__(self):
        return self.v


check_err("dq_idx_ml", lambda: deque([], Idx(3)))

d = deque([1, 2], 3)
check_err("dq_set_ml", lambda: setattr(d, "maxlen", 5))
check_err("dq_del_ml", lambda: delattr(d, "maxlen"))

# ---- deque: append / appendleft / pop / popleft / wrap & grow & shrink -----

d = deque()
for i in range(40):
    d.append(i)
    d.appendleft(-i - 1)
print("DQ_GROW", len(d), d[0], d[-1], d[39], d[40])
popped_l = [d.popleft() for _ in range(38)]
popped_r = [d.pop() for _ in range(38)]
print("DQ_SHRINK", len(d), list(d), popped_l[:3], popped_l[-3:],
      popped_r[:3], popped_r[-3:])
d.pop()
d.popleft()
print("DQ_DRAINED", len(d), d)
check_err("dq_pop_empty", lambda: d.pop())
check_err("dq_popleft_empty", lambda: d.popleft())

# Bounded deque eviction (including power-of-2 boundary maxlen=8)
for ml in (0, 1, 3, 8, 9):
    b = deque(maxlen=ml)
    for i in range(15):
        b.append(i)
    r1 = list(b)
    for i in range(15):
        b.appendleft(100 + i)
    r2 = list(b)
    print("DQ_BOUNDED", ml, r1, r2)

# Eviction triggers __del__ in consistent state
evicted = []


class Track:
    def __init__(self, v, dq):
        self.v = v
        self.dq = dq

    def __del__(self):
        evicted.append((self.v, len(self.dq)))


bd = deque(maxlen=2)
bd.append(Track("a", bd))
bd.append(Track("b", bd))
bd.append(Track("c", bd))
bd.appendleft(Track("d", bd))
bd.clear()
print("DQ_EVICT_DEL", evicted)

# ---- deque: extend / extendleft / self-extend / clear ----------------------

d = deque([1, 2])
d.extend([3, 4])
d.extendleft([0, -1])
print("DQ_EXT", d)
d.extend(d)
print("DQ_SELF_EXT", d)
d2 = deque([1, 2, 3])
d2.extendleft(d2)
print("DQ_SELF_EXTL", d2)

# Bounded extend with maxlen=0 consumes generator without mutating state
consumed = []


def gen():
    for x in range(4):
        consumed.append(x)
        yield x


d0 = deque(maxlen=0)
it0 = iter(d0)
d0.extend(gen())
print("DQ_EXT_ML0", d0, consumed, list(it0))
d0.extendleft([1, 2, 3])
print("DQ_EXTL_ML0", d0)

# Re-entrant clear
reent = []


class ReentClear:
    def __init__(self, dq):
        self.dq = dq

    def __del__(self):
        reent.append(len(self.dq))
        self.dq.append(999)


rd = deque()
rd.append(ReentClear(rd))
rd.clear()
print("DQ_REENT_CLEAR", reent, list(rd))

# ---- deque: copy / __copy__ / subclass copy --------------------------------

d = deque([1, 2, 3], 5)
c1 = d.copy()
c2 = d.__copy__()
print("DQ_COPY", c1 == d, c1 is not d, c1.maxlen, c2 == d, c2.maxlen)


class SubDeque(deque):
    pass


sd = SubDeque([1, 2], 4)
sc = sd.copy()
print("DQ_SUBCOPY", type(sc) is SubDeque, sc, sc.maxlen)
sd2 = SubDeque([1, 2])
sc2 = sd2.copy()
print("DQ_SUBCOPY2", type(sc2) is SubDeque, sc2, sc2.maxlen)


class BadCopyDeque(deque):
    def __new__(cls, *args):
        if args:
            return [1, 2]
        return super().__new__(cls)


bcd = BadCopyDeque()
check_err("dq_badcopy", lambda: bcd.copy())

# ---- deque: count / contains / index / remove ------------------------------

d = deque([1, 2, 3, 2, 1, 2])
print("DQ_COUNT", d.count(2), d.count(99))
print("DQ_IN", 2 in d, 99 in d, 2 not in d)
print("DQ_INDEX", d.index(2), d.index(2, 2), d.index(2, 2, 4),
      d.index(2, -3), d.index(2, -100, 100), d.index(2, Idx(4)))
check_err("dq_index_miss", lambda: d.index(99))
check_err("dq_index_slice_miss", lambda: d.index(2, 2, 3))
check_err("dq_index_0args", lambda: d.index())
check_err("dq_index_4args", lambda: d.index(1, 0, 1, 2))
check_err("dq_index_kw", lambda: d.index(1, start=0))
check_err("dq_index_none", lambda: d.index(1, None))
check_err("dq_index_none2", lambda: d.index(1, 0, None))

d = deque([10, 20, 30, 20, 40])
d.remove(20)
print("DQ_REM1", d)
d.remove(10)
d.remove(40)
print("DQ_REM2", d)
check_err("dq_rem_miss", lambda: d.remove(99))

# ---- deque: insert / reverse / rotate --------------------------------------

d = deque([1, 2, 3, 4])
d.insert(0, 100)
d.insert(10, 200)
d.insert(-10, 300)
d.insert(2, 400)
d.insert(-2, 500)
d.insert(Idx(1), 600)
print("DQ_INSERT", d)
check_err("dq_ins_0", lambda: d.insert())
check_err("dq_ins_1", lambda: d.insert(0))
check_err("dq_ins_3", lambda: d.insert(0, 1, 2))
check_err("dq_ins_kw", lambda: d.insert(0, x=1))
check_err("dq_ins_str", lambda: d.insert("a", 1))
check_err("dq_ins_full", lambda: deque([1, 2], 2).insert(0, 3))
check_err("dq_ins_ml0", lambda: deque([], 0).insert(0, 1))

# reverse (odd, even, empty, single, wrapped)
for init in ([], [1], [1, 2], [1, 2, 3, 4, 5]):
    dr = deque(init)
    dr.appendleft(-1)
    dr.popleft()
    dr.reverse()
    print("DQ_REV", init, list(dr))

# rotate (default, pos, neg, 0, huge, empty, single, full cap=8)
for init in ([], [1], [1, 2, 3, 4, 5], list(range(8))):
    for step in (None, 0, 1, -1, 3, -3, 100, -100):
        dr = deque(init)
        if step is None:
            dr.rotate()
        else:
            dr.rotate(step)
        print("DQ_ROT", len(init), step, list(dr))

dr = deque([1, 2, 3])
dr.rotate(Idx(2))
print("DQ_ROT_IDX", dr)
check_err("dq_rot_2", lambda: dr.rotate(1, 2))
check_err("dq_rot_kw", lambda: dr.rotate(n=1))
check_err("dq_rot_str", lambda: dr.rotate("a"))
check_err("dq_rot_big", lambda: dr.rotate(10**40))

# ---- deque: indexing / setitem / delitem / slice errors --------------------

d = deque([10, 20, 30, 40, 50])
print("DQ_GET", d[0], d[-1], d[2], d[Idx(-2)])
d[1] = 200
d[-1] = 500
print("DQ_SET", d)
del d[0]
del d[-1]
del d[1]
print("DQ_DEL", d)

check_err("dq_oob_get", lambda: d[5])
check_err("dq_oob_nget", lambda: d[-5])
check_err("dq_oob_set", lambda: d.__setitem__(5, 1))
check_err("dq_oob_del", lambda: d.__delitem__(5))
check_err("dq_slice_get", lambda: d[0:1])
check_err("dq_slice_set", lambda: d.__setitem__(slice(0, 1), [1]))
check_err("dq_slice_del", lambda: d.__delitem__(slice(0, 1)))


def set_slice():
    d[0:1] = [1]


def del_slice():
    del d[0:1]


check_err("dq_slice_stmt_set", set_slice)
check_err("dq_slice_stmt_del", del_slice)

# ---- deque: +, +=, *, *= ---------------------------------------------------

a = deque([1, 2], 4)
b = deque([3, 4, 5])
c = a + b
print("DQ_ADD", c, c.maxlen, a)
check_err("dq_add_list", lambda: a + [1])

a2 = deque([1, 2], 4)
ref = a2
a2 += [3, 4, 5]
print("DQ_IADD", a2, a2 is ref, a2.maxlen)

for base in (deque([]), deque([7]), deque([1, 2, 3]),
             deque([7], 3), deque([1, 2, 3], 5)):
    for n in (-2, 0, 1, 2, 4):
        print("DQ_MUL", base, n, base * n, n * base)
        m = base.copy()
        orig = m
        m *= n
        print("DQ_IMUL", m, m is orig, m.maxlen)

check_err("dq_mul_str", lambda: deque([1]) * "a")
check_err("dq_mul_big", lambda: deque([1, 2]) * 10**40)

# ---- deque: comparisons, repr recursion, hash, pattern matching ------------

print("DQ_CMP",
      deque([1, 2]) == deque([1, 2]),
      deque([1, 2]) == [1, 2],
      deque([1, 2]) != [1, 2],
      deque([1, 2]) < deque([1, 3]),
      deque([1, 2]) < deque([1, 2, 0]),
      deque([1, 2]) <= deque([1, 2]),
      deque([1, 3]) > deque([1, 2]),
      deque([1, 2]) >= deque([1, 2]))
check_err("dq_lt_list", lambda: deque([1]) < [1])

nan = float("nan")
dn = deque([nan])
print("DQ_NAN_SELF", dn == dn, dn != dn, dn == deque([nan]))


class CustomLt:
    def __eq__(self, o):
        return False

    def __lt__(self, o):
        return "yes"


print("DQ_CUSTOM_LT", deque([CustomLt()]) < deque([CustomLt()]))

# Self-referential repr
dr = deque([1])
dr.append(dr)
print("DQ_SELF_REPR", repr(dr))
dr.clear()

check_err("dq_hash", lambda: hash(deque()))

# Pattern matching
match deque([10, 20, 30]):
    case [first, *rest]:
        print("DQ_MATCH", first, rest)

# ---- deque: mutation during iteration & searches ---------------------------

for label, action in (
    ("append", lambda dq: dq.append(9)),
    ("pop", lambda dq: dq.pop()),
    ("rotate0", lambda dq: dq.rotate(0)),
    ("rotate1", lambda dq: dq.rotate(1)),
    ("clear", lambda dq: dq.clear()),
    ("reverse", lambda dq: dq.reverse()),
    ("setitem", lambda dq: dq.__setitem__(0, 99)),
    ("delitem", lambda dq: dq.__delitem__(0)),
    ("extend_empty", lambda dq: dq.extend([])),
):
    dq = deque([1, 2, 3])
    it = iter(dq)
    first = next(it)
    action(dq)
    check_err("mut_iter_" + label, lambda: next(it))

# Exhausted forward vs reverse iterator after mutation
for mk_name, mk in (("iter", iter), ("reversed", reversed)):
    dq = deque([1])
    it = mk(dq)
    next(it)
    check_err("exhaust1_" + mk_name, lambda: next(it))
    dq.append(2)
    check_err("exhaust2_" + mk_name, lambda: next(it))

# Mutation inside __eq__ during count / contains / index / remove / cmp


class Mutator:
    def __init__(self, dq):
        self.dq = dq

    def __eq__(self, other):
        self.dq.append(999)
        return False


for op_name, op in (
    ("count", lambda dq, m: dq.count(m)),
    ("contains", lambda dq, m: m in dq),
    ("index", lambda dq, m: dq.index(m)),
    ("remove", lambda dq, m: dq.remove(m)),
):
    dq = deque([1, 2, 3])
    m = Mutator(dq)
    check_err("mut_" + op_name, lambda: op(dq, m))

dq1 = deque([1, 2])
dq2 = deque([Mutator(dq1), 2])
check_err("mut_cmp", lambda: dq1 == dq2)

# ---- deque: iterators, __length_hint__, __reduce__, weakref, GC ------------

d = deque([10, 20, 30, 40])
it = iter(d)
print("IT_SELF", iter(it) is it, it.__length_hint__())
print("IT_NEXT", next(it), it.__length_hint__())
red = it.__reduce__()
print("IT_RED", red[0], red[1])
it2 = red[0](*red[1])
print("IT_REBUILT", list(it2), list(it))

rit = reversed(d)
print("RIT_SELF", iter(rit) is rit, rit.__length_hint__())
print("RIT_NEXT", next(rit), rit.__length_hint__())
rred = rit.__reduce__()
print("RIT_RED", rred[0], rred[1])
rit2 = rred[0](*rred[1])
print("RIT_REBUILT", list(rit2), list(rit))

print("IT_DIRECT",
      list(_deque_iterator(d)),
      list(_deque_iterator(d, 2)),
      list(_deque_iterator(d, -5)),
      list(_deque_iterator(d, 99)),
      list(_deque_reverse_iterator(d)),
      list(_deque_reverse_iterator(d, 2)),
      list(_deque_reverse_iterator(d, -5)),
      list(_deque_reverse_iterator(d, 99)))

check_err("it_0", lambda: _deque_iterator())
check_err("it_bad", lambda: _deque_iterator(1))
check_err("it_bad2", lambda: _deque_iterator(d, "a"))
check_err("it_3", lambda: _deque_iterator(d, 1, 2))
check_err("rit_bad", lambda: _deque_reverse_iterator(1))

# deque.__reduce__
for dq in (deque([1, 2, 3]), deque([1, 2], 5)):
    cls, args, state, it = dq.__reduce__()
    rebuilt = cls(*args)
    rebuilt.extend(it)
    print("DQ_RED", cls, args, state, rebuilt, rebuilt.maxlen)


class AttrDeque(deque):
    pass


ad = AttrDeque([1, 2])
ad.tag = "hi"
cls, args, state, it = ad.__reduce__()
print("DQ_SUBRED", cls is AttrDeque, args, state, list(it))


class StateDeque(deque):
    def __getstate__(self):
        return ("custom", len(self))


std_d = StateDeque([1, 2])
print("DQ_GETSTATE", std_d.__reduce__()[2])

# __sizeof__
d_small = deque()
d_big = deque(range(100))
print("DQ_SIZEOF", isinstance(d_small.__sizeof__(), int),
      d_big.__sizeof__() > d_small.__sizeof__())

# Weakref on deque
wr_fired = []
dw = deque([1, 2, 3])
wr = _weakref.ref(dw, lambda r: wr_fired.append(r() is None))
print("DQ_WR_ALIVE", wr() is dw, _weakref.getweakrefcount(dw))
del dw
print("DQ_WR_DEAD", wr() is None, wr_fired)

# GC cycle collection for deque + iterator
gc.collect()
cyc_fired = []
dc = deque()
dc.append(dc)
dc.append(iter(dc))
cwr = _weakref.ref(dc, lambda r: cyc_fired.append(True))
del dc
gc.collect()
print("DQ_GC_CYC", cwr() is None, cyc_fired)

# ---- defaultdict -----------------------------------------------------------

dd = defaultdict()
print("DD_EMPTY", dd, dd.default_factory, len(dd), bool(dd))
dd_int = defaultdict(int, a=1, b=2)
print("DD_INT", dd_int, dd_int["a"], dd_int["c"], dict(dd_int))
print("DD_POSONLY", defaultdict(default_factory=int))
print("DD_PAIRS", defaultdict(list, [("x", [1])], y=[2]))

# default_factory get / set / del
dd = defaultdict(int, a=1)
dd.default_factory = list
dd["b"].append(42)
print("DD_SET_DF", dd)
dd.default_factory = 123
print("DD_NONCALL_DF", dd.default_factory, repr(dd))
check_err("DD_CALL_NONCALL", lambda: dd["missing"])
del dd.default_factory
print("DD_DEL_DF", dd.default_factory, repr(dd))
check_err("DD_MISS_NONE", lambda: dd["missing"])

# Tuple key in KeyError preserves single-arg tuple wrapping
try:
    defaultdict()[(1, 2)]
except KeyError as e:
    print("DD_TUP_KEYERR", e.args)

# get / in do NOT invoke __missing__
dd = defaultdict(int)
print("DD_NO_MISS", "x" in dd, dd.get("x"), dd.get("x", 99), len(dd))

# Factory raising exception does not insert
def boom():
    raise ValueError("boom")


dd_boom = defaultdict(boom)
check_err("DD_BOOM", lambda: dd_boom["k"])
print("DD_BOOM_LEN", len(dd_boom))

# Init errors & re-init
check_err("dd_bad_df", lambda: defaultdict(1))
check_err("dd_too_many", lambda: defaultdict(int, [(1, 2)], 3))
dd_re = defaultdict(int, a=1)
dd_re.__init__(list, b=2)
print("DD_REINIT", dd_re)
dd_re.__init__()
print("DD_REINIT0", dd_re)

# copy / __copy__ / subclass copy
dd = defaultdict(int, a=1)
c1 = dd.copy()
c2 = dd.__copy__()
print("DD_COPY", type(c1) is defaultdict, c1 == dd, c1 is not dd,
      c1.default_factory is int, c2 == dd, c2.default_factory is int)


class SubDD(defaultdict):
    pass


sdd = SubDD(list, x=[1])
sdd_c = sdd.copy()
print("DD_SUBCOPY", type(sdd_c) is SubDD, sdd_c.default_factory is list, sdd_c)

# repr recursion
dd_r1 = defaultdict(int)
dd_r1[1] = dd_r1
print("DD_REPR_VAL", repr(dd_r1))
dd_r1.clear()

dd_r2 = defaultdict()
dd_r2.default_factory = dd_r2
print("DD_REPR_DF", repr(dd_r2))
dd_r2.default_factory = None

# __reduce__
for x in (defaultdict(None, a=1), defaultdict(int, a=1, b=2)):
    cls, args, state, seq_it, dict_it = x.__reduce__()
    rebuilt = cls(*args)
    rebuilt.update(dict_it)
    print("DD_RED", cls, args, state, seq_it, rebuilt)

# | and |=
d1 = defaultdict(int, a=1, b=2)
d2 = {"b": 20, "c": 30}
r1 = d1 | d2
r2 = d2 | d1
r3 = d1 | defaultdict(list, c=99)
print("DD_OR1", type(r1) is defaultdict, r1.default_factory is int, r1)
print("DD_OR2", type(r2) is defaultdict, r2.default_factory is int, r2)
print("DD_OR3", type(r3) is defaultdict, r3.default_factory is int, r3)
d1 |= [("d", 40)]
print("DD_IOR", d1)
check_err("dd_or_int", lambda: d1 | 1)
check_err("int_or_dd", lambda: 1 | d1)

# Equality with dict, unhashable, weakref
print("DD_EQ", defaultdict(int, a=1) == {"a": 1},
      defaultdict(int, a=1) == defaultdict(list, a=1))
check_err("dd_hash", lambda: hash(defaultdict()))
check_err("dd_weakref", lambda: _weakref.ref(defaultdict()))

# GC cycle on defaultdict subclass (with weakref)
gc.collect()
dd_cyc_fired = []
sdd_cyc = SubDD()
sdd_cyc.default_factory = sdd_cyc
sdd_cyc["self"] = sdd_cyc
dd_wr = _weakref.ref(sdd_cyc, lambda r: dd_cyc_fired.append(True))
del sdd_cyc
gc.collect()
print("DD_GC_CYC", dd_wr() is None, dd_cyc_fired)

# ---- _tuplegetter ----------------------------------------------------------

tg = _tuplegetter(1, "second item")
print("TG_REPR", repr(tg), tg.__doc__)
print("TG_GET", tg.__get__((10, 20, 30), tuple), tg.__get__((10, 20, 30)),
      tg.__get__(None, tuple) is tg)
check_err("tg_get_nn", lambda: tg.__get__(None, None))
check_err("tg_get_n", lambda: tg.__get__(None))
check_err("tg_get_bad", lambda: tg.__get__(42, int))
check_err("tg_get_oob", lambda: tg.__get__((10,), tuple))
check_err("tg_get_neg", lambda: _tuplegetter(-1, "d").__get__((10, 20)))
check_err("tg_set", lambda: tg.__set__((10, 20), 99))
check_err("tg_del", lambda: tg.__delete__((10, 20)))

tg.__doc__ = "updated"
print("TG_DOC_SET", tg.__doc__, repr(tg))
print("TG_RED", tg.__reduce__())
del tg.__doc__
print("TG_DOC_DEL", tg.__doc__, repr(tg))

check_err("tg_0", lambda: _tuplegetter())
check_err("tg_1", lambda: _tuplegetter(0))
check_err("tg_3", lambda: _tuplegetter(0, "a", "b"))
check_err("tg_kw", lambda: _tuplegetter(0, doc="a"))
check_err("tg_str", lambda: _tuplegetter("a", "d"))
check_err("tg_sub", lambda: type("SubTG", (_tuplegetter,), {}))


class Point(tuple):
    x = _tuplegetter(0, "x coord")
    y = _tuplegetter(1, "y coord")


pt = Point((3, 4))
print("TG_CLASS", pt.x, pt.y, Point.x, Point.x.__doc__)
check_err("tg_attr_set", lambda: setattr(pt, "x", 9))
check_err("tg_attr_del", lambda: delattr(pt, "x"))

# ---- _count_elements -------------------------------------------------------

m = {}
_count_elements(m, ["a", "b", "a", "c", "a", "b"])
print("CE_DICT", m)

m2 = {"a": 10, "x": 1.5}
_count_elements(m2, ["a", "x", "b"])
print("CE_EXISTING", m2)


class DictSub(dict):
    pass


ds = DictSub()
_count_elements(ds, "abracadabra")
print("CE_DICTSUB", ds)


class CustomMap:
    def __init__(self):
        self.data = {}

    def get(self, k, default=None):
        return self.data.get(k, default)

    def __setitem__(self, k, v):
        self.data[k] = v


cm = CustomMap()
_count_elements(cm, [1, 2, 1, 3, 1])
print("CE_CUSTOM", cm.data)


class OverDict(dict):
    def __init__(self):
        super().__init__()
        self.sets = 0

    def __setitem__(self, k, v):
        self.sets += 1
        super().__setitem__(k, v)


od = OverDict()
_count_elements(od, ["p", "q", "p"])
print("CE_OVERDICT", dict(od), od.sets)

check_err("ce_0", lambda: _count_elements())
check_err("ce_3", lambda: _count_elements({}, [], 1))
check_err("ce_kw", lambda: _count_elements(mapping={}, iterable=[]))
check_err("ce_noniter", lambda: _count_elements({}, 123))
check_err("ce_unhash", lambda: _count_elements({}, [[]]))
