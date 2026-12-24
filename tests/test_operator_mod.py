# Differential tests for the _operator accelerator and operator integration.
import _operator
import gc
import operator

def check_err(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except Exception as e:
        print(f"ERR {type(e).__name__}: {e}")
    else:
        print("NO_ERR")

# ---- module exports ----
print("exports:", sorted(x for x in _operator.__dict__ if not x.startswith("__")))
print("reexports:", operator.add is _operator.add, operator.__add__ is _operator.add)
print("types:", operator.itemgetter is _operator.itemgetter,
      operator.attrgetter is _operator.attrgetter,
      operator.methodcaller is _operator.methodcaller)

# ---- unary operations ----
print("unary:", _operator.neg(5), _operator.pos(-3), _operator.abs(-7),
      _operator.inv(5), _operator.invert(5))
print("bool:", _operator.truth(1), _operator.truth(0), _operator.truth([]),
      _operator.not_(1), _operator.not_(0), _operator.not_(""))

def check_err_type(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except Exception as e:
        print(f"ERR_TYPE {type(e).__name__}")
    else:
        print("NO_ERR")

class MyIdx:
    def __index__(self):
        return 17
class MyIntSub(int):
    def __index__(self):
        return 999
print("index:", _operator.index(42), _operator.index(True),
      type(_operator.index(True)), _operator.index(MyIntSub(5)),
      type(_operator.index(MyIntSub(5))), _operator.index(MyIdx()))
check_err(_operator.index, 3.14)
check_err(_operator.neg, "abc")
check_err(_operator.invert, 1.5)
check_err_type(_operator.truth)
check_err_type(_operator.truth, 1, 2)
check_err_type(_operator.truth, a=1)

# ---- binary arithmetic & bitwise ----
print("arith:", _operator.add(3, 4), _operator.sub(10, 3), _operator.mul(6, 7),
      _operator.truediv(7, 2), _operator.floordiv(7, 2), _operator.mod(7, 4),
      _operator.pow(2, 10))
print("bits:", _operator.lshift(1, 5), _operator.rshift(32, 2),
      _operator.and_(0b1100, 0b1010), _operator.xor(0b1100, 0b1010),
      _operator.or_(0b1100, 0b1010))
print("seq add/mul:", _operator.add([1], [2]), _operator.mul("ab", 3))

class Mat:
    def __init__(self, v):
        self.v = v
    def __matmul__(self, other):
        return Mat(self.v * other.v)
    def __imatmul__(self, other):
        self.v *= other.v
        return self
    def __repr__(self):
        return f"Mat({self.v})"

m1 = Mat(3)
m2 = Mat(4)
print("matmul:", _operator.matmul(m1, m2))
check_err(_operator.matmul, 1, 2)
check_err(_operator.add, 1)
check_err(_operator.add, 1, 2, 3)
check_err(_operator.add, a=1, b=2)

# ---- in-place operations ----
print("i-imm:", _operator.iadd(3, 4), _operator.isub(10, 3),
      _operator.imul(6, 7), _operator.itruediv(7, 2),
      _operator.ifloordiv(7, 2), _operator.imod(7, 4),
      _operator.ipow(2, 5), _operator.ilshift(1, 4),
      _operator.irshift(16, 2), _operator.iand(7, 3),
      _operator.ixor(7, 3), _operator.ior(4, 2))

lst = [1, 2]
lst2 = _operator.iadd(lst, [3, 4])
print("iadd list:", lst2 is lst, lst)
lst3 = _operator.imul(lst, 2)
print("imul list:", lst3 is lst, lst)

m3 = Mat(5)
m4 = _operator.imatmul(m3, Mat(6))
print("imatmul:", m4 is m3, m3)

s1 = {1, 2, 3}
s2 = _operator.iand(s1, {2, 3, 4})
print("iand set:", s2 is s1, sorted(s1))

# ---- comparisons & identity ----
print("cmp:", _operator.lt(1, 2), _operator.le(2, 2), _operator.eq(2, 2),
      _operator.ne(2, 3), _operator.ge(3, 2), _operator.gt(3, 2))

class WeirdCmp:
    def __lt__(self, other):
        return "custom-lt"
print("weird cmp:", _operator.lt(WeirdCmp(), 1))

obj_a = object()
obj_b = object()
print("is:", _operator.is_(obj_a, obj_a), _operator.is_(obj_a, obj_b),
      _operator.is_not(obj_a, obj_a), _operator.is_not(obj_a, obj_b))

# ---- sequence & mapping operations ----
print("concat:", _operator.concat([1, 2], [3]), _operator.concat("a", "b"),
      _operator.concat((1,), (2, 3)))
cl = [1]
cl2 = _operator.iconcat(cl, [2, 3])
print("iconcat:", cl2 is cl, cl)

class MySeq:
    def __init__(self, items):
        self.items = list(items)
    def __getitem__(self, i):
        return self.items[i]
    def __add__(self, other):
        return MySeq(self.items + other.items)
    def __iadd__(self, other):
        self.items.extend(other.items)
        return self

ms1 = MySeq([1, 2])
ms2 = MySeq([3])
print("custom concat:", _operator.concat(ms1, ms2).items)
ms3 = _operator.iconcat(ms1, ms2)
print("custom iconcat:", ms3 is ms1, ms1.items)
check_err(_operator.concat, 1, 2)
check_err(_operator.concat, {}, {})
check_err(_operator.iconcat, 1, 2)

print("contains:", _operator.contains([1, 2, 3], 2),
      _operator.contains([1, 2, 3], 9),
      _operator.contains({"a": 1}, "a"),
      _operator.contains("hello", "ell"))
check_err(_operator.contains, 42, 1)

nan = float("nan")
print("countOf:", _operator.countOf([1, 2, 1, 3, 1], 1),
      _operator.countOf((x % 2 for x in range(5)), 1),
      _operator.countOf([nan, 1, nan], nan))
print("indexOf:", _operator.indexOf([10, 20, 30, 20], 20),
      _operator.indexOf((x * 10 for x in range(5)), 30),
      _operator.indexOf([1, nan, 2], nan))
check_err(_operator.indexOf, [1, 2, 3], 99)
check_err(_operator.countOf, 42, 1)
check_err(_operator.indexOf, 42, 1)

d = {"a": 1, "b": 2}
print("getitem:", _operator.getitem(d, "a"), _operator.getitem([10, 20], -1))
print("setitem:", _operator.setitem(d, "c", 3), d["c"])
print("delitem:", _operator.delitem(d, "a"), sorted(d.items()))
check_err(_operator.getitem, d, "missing")
check_err(_operator.delitem, d, "missing")
check_err(_operator.setitem, (1, 2), 0, 9)

# ---- length_hint ----
class HasHint:
    def __init__(self, v):
        self.v = v
    def __length_hint__(self):
        return self.v

print("length_hint:", _operator.length_hint([1, 2, 3]),
      _operator.length_hint(iter([1, 2, 3, 4])),
      _operator.length_hint(HasHint(7)),
      _operator.length_hint(HasHint(NotImplemented), 99),
      _operator.length_hint(object(), 12))
check_err(_operator.length_hint, HasHint(-1))
check_err(_operator.length_hint, HasHint("bad"))
check_err(_operator.length_hint, [], "bad")

# ---- call ----
def target(a, b, c=3):
    return (a, b, c)
print("call:", _operator.call(target, 1, 2), _operator.call(target, 1, b=20, c=30))
check_err(_operator.call)
check_err(_operator.call, x=1)
check_err(_operator.call, 123)

# ---- _compare_digest ----
print("cd str:", _operator._compare_digest("abc", "abc"),
      _operator._compare_digest("abc", "abd"),
      _operator._compare_digest("abc", "abcd"),
      _operator._compare_digest("", ""))
print("cd bytes:", _operator._compare_digest(b"abc", b"abc"),
      _operator._compare_digest(b"abc", b"xyz"),
      _operator._compare_digest(b"abc", bytearray(b"abc")),
      _operator._compare_digest(bytearray(b"ab"), b"abc"))
check_err(_operator._compare_digest, "caf\xe9", "caf\xe9")
check_err(_operator._compare_digest, "abc", b"abc")
check_err(_operator._compare_digest, 123, 456)
check_err(_operator._compare_digest, b"abc", 123)

# ---- itemgetter ----
ig1 = _operator.itemgetter(1)
ig_neg = _operator.itemgetter(-1)
ig_key = _operator.itemgetter("k")
ig_multi = _operator.itemgetter(2, 0, 1)
print("ig call:", ig1([10, 20, 30]), ig_neg((10, 20, 30)),
      ig_key({"k": 99}), ig_multi("abc"))
print("ig sort:", sorted([(2, "b"), (1, "c"), (1, "a")], key=_operator.itemgetter(0, 1)))
print("ig repr:", repr(ig1), repr(ig_multi))
r1 = ig1.__reduce__()
r2 = ig_multi.__reduce__()
print("ig reduce:", r1, r2, r1[0](*r1[1])([7, 8]), r2[0](*r2[1])("xyz"))

# Recursive itemgetter repr & GC
box = []
ig_cyc = _operator.itemgetter(box)
box.append(ig_cyc)
print("ig cyclic repr:", repr(ig_cyc))
del ig_cyc, box
gc.collect()
print("ig gc ok")

check_err(_operator.itemgetter)
check_err(_operator.itemgetter, x=1)
check_err(ig1)
check_err(ig1, [1, 2], [3, 4])
check_err(ig1, obj=[1, 2])
check_err(type, "SubIG", (_operator.itemgetter,), {})

# ---- attrgetter ----
class Node:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)

root = Node(a=Node(b=Node(c=42)), x=7, y=Node(z=9))
ag1 = _operator.attrgetter("x")
ag_dot = _operator.attrgetter("a.b.c")
ag_multi = _operator.attrgetter("x", "a.b.c", "y.z")
print("ag call:", ag1(root), ag_dot(root), ag_multi(root))
print("ag repr:", repr(ag1), repr(ag_dot), repr(ag_multi))
ar1 = ag1.__reduce__()
ar2 = ag_dot.__reduce__()
ar3 = ag_multi.__reduce__()
print("ag reduce:", ar1, ar2, ar3, ar2[0](*ar2[1])(root), ar3[0](*ar3[1])(root))

check_err(ag_dot, Node(a=Node()))
check_err(_operator.attrgetter)
check_err(_operator.attrgetter, x="a")
check_err(_operator.attrgetter, 123)
check_err(ag1)
check_err(ag1, root, root)
check_err(ag1, obj=root)
check_err(type, "SubAG", (_operator.attrgetter,), {})

# ---- methodcaller ----
mc0 = _operator.methodcaller("upper")
mc1 = _operator.methodcaller("split", ",")
mc2 = _operator.methodcaller("replace", "a", "A", 1)

class Greeter:
    def greet(self, who, punct="!", upper=False):
        s = f"hi {who}{punct}"
        return s.upper() if upper else s

mc_kw = _operator.methodcaller("greet", "world", upper=True, punct="?")
print("mc call:", mc0("abc"), mc1("a,b,c"), mc2("abac"), mc_kw(Greeter()))
print("mc repr:", repr(mc0), repr(mc1), repr(mc_kw))

mr0 = mc0.__reduce__()
mr1 = mc1.__reduce__()
mr_kw = mc_kw.__reduce__()
print("mc reduce:", mr0, mr1, mr_kw)
print("mc roundtrip:", mr0[0](*mr0[1])("hi"), mr1[0](*mr1[1])("x,y"),
      mr_kw[0](*mr_kw[1])(Greeter()))

# Recursive methodcaller repr & GC
mbox = []
mc_cyc = _operator.methodcaller("f", mbox)
mbox.append(mc_cyc)
print("mc cyclic repr:", repr(mc_cyc))
del mc_cyc, mbox
gc.collect()
print("mc gc ok")

check_err(_operator.methodcaller)
check_err(_operator.methodcaller, 123)
check_err(mc0)
check_err(mc0, "a", "b")
check_err(mc0, obj="a")
check_err(mc0, 123)
check_err(type, "SubMC", (_operator.methodcaller,), {})
