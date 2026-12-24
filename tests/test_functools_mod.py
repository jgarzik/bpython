# Differential tests for the _functools native module.
import _functools
import _weakref
import gc

def check_err(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except Exception as e:
        print(f"ERR {type(e).__name__}: {e}")
    else:
        print("NO_ERR")

# ---- module exports ----
print("exports:", sorted(x for x in _functools.__dict__ if not x.startswith("__")))

# ---- reduce ----
print("reduce sum:", _functools.reduce(lambda a, b: a + b, [1, 2, 3, 4, 5]))
print("reduce init:", _functools.reduce(lambda a, b: a + b, [1, 2, 3], 10))
print("reduce empty init:", _functools.reduce(lambda a, b: a + b, [], 99))
print("reduce single:", _functools.reduce(lambda a, b: a * b, [42]))
print("reduce single init:", _functools.reduce(lambda a, b: a * b, [3], 7))
print("reduce gen:", _functools.reduce(lambda a, b: a + b, (x * x for x in range(1, 5))))

check_err(_functools.reduce, lambda a, b: a + b, [])
check_err(_functools.reduce, lambda a, b: a + b, 123)
check_err(_functools.reduce, lambda a, b: a + b)
check_err(_functools.reduce, lambda a, b: a + b, [1], 2, 3)
check_err(_functools.reduce, lambda a, b: a + b, [1], initial=0)

class BadIter:
    def __iter__(self):
        raise ValueError("boom iter")
check_err(_functools.reduce, lambda a, b: a + b, BadIter())

def bad_fn(a, b):
    raise ZeroDivisionError("boom fn")
check_err(_functools.reduce, bad_fn, [1, 2])

# ---- cmp_to_key and KeyWrapper ----
def rev_cmp(a, b):
    return (b > a) - (b < a)

K = _functools.cmp_to_key(rev_cmp)
print("K type:", type(K), type(K).__hash__)
print("sorted rev:", sorted([3, 1, 4, 1, 5, 9, 2], key=K))

K2 = _functools.cmp_to_key(mycmp=lambda a, b: len(a) - len(b))
print("sorted len:", sorted(["ccc", "a", "bb"], key=K2))

k1 = K(10)
k2 = K(obj=20)
print("k ops:", k1 < k2, k1 <= k2, k1 == k2, k1 != k2, k1 > k2, k1 >= k2)
print("k eq self:", k1 == K(10), k1 <= K(10), k1 >= K(10), k1 != K(10))

print("K.obj:", K.obj, "k1.obj:", k1.obj)
k1.obj = 30
print("k1.obj set:", k1.obj, k1 < k2)
del k1.obj
print("k1.obj del:", k1.obj)
del k1.obj
print("k1.obj del2:", k1.obj)
check_err(lambda: k1 < k2)
check_err(lambda: K < K)
check_err(lambda: k2 < 20)
check_err(hash, k2)
check_err(type(K))
check_err(_functools.cmp_to_key)
check_err(_functools.cmp_to_key, rev_cmp, rev_cmp)
check_err(K)
check_err(K, 1, 2)

# Non-bool richcompare from custom comparator
class CustomCmpVal:
    def __init__(self, v):
        self.v = v
    def __lt__(self, other):
        return f"lt:{self.v}:{other}"
    def __eq__(self, other):
        return f"eq:{self.v}:{other}"

Kc = _functools.cmp_to_key(lambda a, b: CustomCmpVal(a - b))
print("custom cmp:", Kc(5) < Kc(3), Kc(5) == Kc(5))

# GC cycle on KeyWrapper
kc_cycle = K(None)
kc_cycle.obj = kc_cycle
del kc_cycle
gc.collect()
print("keywrap gc ok")

# ---- partial ----
class SampleFn:
    def __call__(self, a, b, c=3, d=4, **kw):
        return (a, b, c, d, sorted(kw.items()))
    def __repr__(self):
        return "<SampleFn>"

sample = SampleFn()

p = _functools.partial(sample, 1, c=30, x=9)
print("partial call:", p(2))
print("partial override:", p(2, c=300, d=400, x=99, y=8))
print("partial attrs:", p.func is sample, p.args, p.keywords)
print("partial repr:", repr(p))

# Nested partial flattening (no __dict__ on inner)
p1 = _functools.partial(sample, 1, c=10, e=5)
p2 = _functools.partial(p1, 2, c=20, f=6)
print("flatten:", p2.func is sample, p2.args, p2.keywords, p2())

# Nested partial NOT flattened when inner has __dict__
p1d = _functools.partial(sample, 1, c=10)
p1d.tag = "keep"
p2d = _functools.partial(p1d, 2)
print("no flatten with dict:", p2d.func is p1d, p2d.args, p2d())

# Read-only attributes
check_err(setattr, p, "func", sample)
check_err(setattr, p, "args", ())
check_err(setattr, p, "keywords", {})
check_err(delattr, p, "func")

# Managed __dict__
p.extra = "hello"
print("partial dict:", p.extra, p.__dict__)
p.__dict__ = {"z": 7}
print("partial dict replaced:", p.z, hasattr(p, "extra"))
check_err(setattr, p, "__dict__", 123)
check_err(delattr, p, "__dict__")

# Cycle-guarded repr
class IdFn:
    def __call__(self, *a, **kw):
        return a, kw
    def __repr__(self):
        return "<IdFn>"

f_id = IdFn()
pc = _functools.partial(f_id)
pc.keywords["self"] = pc
print("partial cyclic repr:", repr(pc))
pc.keywords.clear()

# __reduce__ and __setstate__
pr = _functools.partial(sample, 1, c=2)
red1 = pr.__reduce__()
print("reduce no dict:", red1[0] is _functools.partial, red1[1], red1[2])
_ = pr.__dict__
red2 = pr.__reduce__()
print("reduce empty dict:", red2[2][3])
pr.k = "v"
red3 = pr.__reduce__()
print("reduce with dict:", red3[2][3])

pr_new = red3[0](*red3[1])
pr_new.__setstate__(red3[2])
print("restored:", pr_new(2), pr_new.__dict__)

pr_new.__setstate__((sample, (10,), None, None))
print("setstate none:", pr_new.args, pr_new.keywords, pr_new.__reduce__()[2][3])

class SubTuple(tuple): pass
class SubDict(dict): pass
pr_new.__setstate__((sample, SubTuple([5]), SubDict(c=50), None))
print("setstate sub:", type(pr_new.args), type(pr_new.keywords), pr_new(6))

check_err(pr_new.__setstate__, 123)
check_err(pr_new.__setstate__, (sample, ()))
check_err(pr_new.__setstate__, (123, (), {}, None))
check_err(pr_new.__setstate__, (sample, [1], {}, None))
check_err(pr_new.__setstate__, (sample, (), [], None))

# Weakref on partial
wr_events = []
pw = _functools.partial(sample, 1)
r = _weakref.ref(pw, lambda ref: wr_events.append("dead"))
print("weakref alive:", r() is pw)
del pw
gc.collect()
print("weakref dead:", r() is None, wr_events)

# Subclassing partial
class MyPartial(_functools.partial):
    pass

mp = MyPartial(sample, 1, c=99)
mp.note = "sub"
print("subclass:", isinstance(mp, _functools.partial), mp(2), mp.note, repr(mp))

# Subclass weakref + GC cycle
mp_events = []
mp2 = MyPartial(sample, 1)
mp2.self_ref = mp2
mp_ref = _weakref.ref(mp2, lambda ref: mp_events.append("sub_dead"))
del mp2
gc.collect()
print("subclass gc+wr:", mp_ref() is None, mp_events)

# Error cases
check_err(_functools.partial)
check_err(_functools.partial, 42)
p_badkw = _functools.partial(f_id)
p_badkw.keywords[1] = 2
check_err(p_badkw)

# ---- _lru_cache_wrapper ----
def make_info(hits, misses, maxsize, currsize):
    return (hits, misses, maxsize, currsize)

def lru(maxsize=128, typed=False):
    def dec(fn):
        w = _functools._lru_cache_wrapper(fn, maxsize, typed, make_info)
        w.__wrapped__ = fn
        w.__qualname__ = fn.__qualname__
        w.cache_parameters = lambda: {"maxsize": maxsize, "typed": typed}
        return w
    return dec

calls = []
@lru(maxsize=3)
def sq(x, y=0):
    calls.append((x, y))
    return x * x + y

print("lru type:", type(sq), sq.__wrapped__ is not sq)
print("lru params:", sq.cache_parameters())
print("lru1:", sq(1), sq(2), sq(3), sq.cache_info())
# Touch 1 so 2 becomes oldest, then insert 4 -> evicts 2
print("lru hit 1:", sq(1), sq.cache_info())
print("lru add 4:", sq(4), sq.cache_info())
print("lru check 1,3,4:", sq(1), sq(3), sq(4), sq.cache_info())
print("lru miss 2:", sq(2), sq.cache_info())
print("calls so far:", len(calls))

sq.cache_clear()
print("after clear:", sq.cache_info())
print("after clear call:", sq(1), sq.cache_info())

# Scalar vs multi-arg vs kwargs
kw_calls = []
@lru(maxsize=8)
def kwf(a, b=1):
    kw_calls.append((a, b))
    return (a, b)

print("kwf:", kwf("hi"), kwf("hi"), kwf(a="hi"), kwf(a="hi"), kwf(1, b=2), kwf(1, b=2))
print("kwf info:", kwf.cache_info(), "calls:", len(kw_calls))

# maxsize=None (infinite)
inf_calls = []
@lru(maxsize=None)
def inf_f(x):
    inf_calls.append(x)
    return x + 1

print("inf:", inf_f(1), inf_f(2), inf_f(1), inf_f.cache_info(), len(inf_calls))
inf_f.cache_clear()
print("inf cleared:", inf_f.cache_info())

# maxsize=0 and negative maxsize (uncached)
zero_calls = []
@lru(maxsize=0)
def zero_f(x):
    zero_calls.append(x)
    return x * 2

print("zero:", zero_f(1), zero_f(1), zero_f.cache_info(), len(zero_calls))

@lru(maxsize=-5)
def neg_f(x):
    return x + 10
print("neg maxsize:", neg_f(1), neg_f(1), neg_f.cache_info())

# typed=False vs typed=True
@lru(maxsize=8, typed=False)
def untyped_f(x, k=0):
    return (x, type(x).__name__, k, type(k).__name__)

print("untyped:", untyped_f(3), untyped_f(3.0), untyped_f.cache_info())

@lru(maxsize=8, typed=True)
def typed_f(x, k=0):
    return (x, type(x).__name__, k, type(k).__name__)

print("typed:", typed_f(3), typed_f(3.0), typed_f(3, k=1), typed_f(3, k=1.0), typed_f.cache_info())

# Descriptor __get__ (method binding on instances!)
class Calc:
    def __init__(self, base):
        self.base = base
    @lru(maxsize=8)
    def add(self, x):
        return self.base + x

c1 = Calc(10)
c2 = Calc(100)
print("method bind:", c1.add(5), c2.add(5), c1.add(5), Calc.add.cache_info())
print("class access:", Calc.add is not None, type(Calc.add))

# Recursive function (fib)
@lru(maxsize=None)
def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)
print("fib(20):", fib(20), fib.cache_info())

# Reentrant cache_clear and same-key recursion inside user function
re_calls = 0
@lru(maxsize=2)
def reentrant_clear(x):
    global re_calls
    re_calls += 1
    if x == 2:
        reentrant_clear.cache_clear()
    return x * 10
print("reentrant clear:", reentrant_clear(1), reentrant_clear(2), reentrant_clear(3), reentrant_clear.cache_info())

@lru(maxsize=2)
def reentrant_same(x, depth=0):
    if depth == 0:
        reentrant_same(x, depth=1)
    return (x, depth)
print("reentrant same:", reentrant_same(1), reentrant_same.cache_info())

# Exceptions not cached; unhashable args don't increment misses
@lru(maxsize=4)
def may_fail(x):
    if x < 0:
        raise ValueError("neg")
    return x
check_err(may_fail, -1)
print("after exc:", may_fail.cache_info())
check_err(may_fail, [1, 2])
print("after unhashable:", may_fail.cache_info())

# __copy__, __deepcopy__, __reduce__, __dict__, weakref
print("lru copy/deepcopy:", fib.__copy__() is fib, fib.__deepcopy__({}) is fib)
print("lru reduce:", fib.__reduce__())
fib.custom_attr = 123
print("lru dict attr:", fib.custom_attr)
check_err(delattr, fib, "__dict__")
check_err(setattr, fib, "__dict__", "nope")

lru_wr_events = []
@lru(maxsize=2)
def temp_cached(x):
    return [temp_cached, x]
temp_cached(1)
temp_ref = _weakref.ref(temp_cached, lambda ref: lru_wr_events.append("lru_dead"))
print("lru wr alive:", temp_ref() is temp_cached)
del temp_cached
gc.collect()
print("lru gc+wr:", temp_ref() is None, lru_wr_events)

# _lru_cache_wrapper keyword args and error cases
w_kw = _functools._lru_cache_wrapper(
    user_function=lambda x: x + 1,
    maxsize=2,
    typed=True,
    cache_info_type=make_info,
)
print("lru kw new:", w_kw(5), w_kw(5.0), w_kw.cache_info())
check_err(_functools._lru_cache_wrapper, 123, 4, False, tuple)
check_err(_functools._lru_cache_wrapper, lambda x: x, "bad", False, tuple)
check_err(_functools._lru_cache_wrapper, lambda x: x, 4)
