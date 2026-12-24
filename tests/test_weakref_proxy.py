# weakref.proxy: ProxyType and CallableProxyType forwarding, reuse,
# callbacks, and ReferenceError once the referent dies.
import _weakref
from _weakref import proxy, ProxyType, CallableProxyType, getweakrefcount


class Box:
    def __init__(self, v):
        self.v = v

    def __str__(self):
        return "Box(" + str(self.v) + ")"

    def __bool__(self):
        return bool(self.v)

    def __len__(self):
        return len(self.v)

    def __contains__(self, x):
        return x in self.v

    def __getitem__(self, k):
        return self.v[k]

    def __setitem__(self, k, val):
        self.v[k] = val

    def __delitem__(self, k):
        del self.v[k]

    def __iter__(self):
        return iter(self.v)

    def __reversed__(self):
        return Box(list(self.v)[::-1])

    def __bytes__(self):
        return b"box"

    def __eq__(self, other):
        if isinstance(other, Box):
            return self.v == other.v
        return self.v == other

    def __lt__(self, other):
        if isinstance(other, Box):
            return self.v < other.v
        return self.v < other


class Num:
    def __init__(self, n):
        self.n = n

    def _u(self, o):
        return o.n if isinstance(o, Num) else o

    def __add__(self, o): return Num(self.n + self._u(o))
    def __radd__(self, o): return Num(o + self.n)
    def __sub__(self, o): return Num(self.n - self._u(o))
    def __mul__(self, o): return Num(self.n * self._u(o))
    def __floordiv__(self, o): return Num(self.n // self._u(o))
    def __mod__(self, o): return Num(self.n % self._u(o))
    def __divmod__(self, o): return divmod(self.n, self._u(o))
    def __pow__(self, o, m=None):
        return Num(pow(self.n, self._u(o)) if m is None else pow(self.n, self._u(o), m))
    def __neg__(self): return Num(-self.n)
    def __pos__(self): return Num(+self.n)
    def __abs__(self): return Num(abs(self.n))
    def __invert__(self): return Num(~self.n)
    def __lshift__(self, o): return Num(self.n << self._u(o))
    def __rshift__(self, o): return Num(self.n >> self._u(o))
    def __and__(self, o): return Num(self.n & self._u(o))
    def __xor__(self, o): return Num(self.n ^ self._u(o))
    def __or__(self, o): return Num(self.n | self._u(o))
    def __matmul__(self, o): return Num(self.n * 100 + self._u(o))
    def __int__(self): return self.n
    def __index__(self): return self.n
    def __iadd__(self, o):
        self.n += self._u(o)
        return self
    def __isub__(self, o):
        self.n -= self._u(o)
        return self
    def __imul__(self, o):
        self.n *= self._u(o)
        return self
    def __ifloordiv__(self, o):
        self.n //= self._u(o)
        return self
    def __imod__(self, o):
        self.n %= self._u(o)
        return self
    def __ipow__(self, o):
        self.n **= self._u(o)
        return self
    def __ilshift__(self, o):
        self.n <<= self._u(o)
        return self
    def __irshift__(self, o):
        self.n >>= self._u(o)
        return self
    def __iand__(self, o):
        self.n &= self._u(o)
        return self
    def __ixor__(self, o):
        self.n ^= self._u(o)
        return self
    def __ior__(self, o):
        self.n |= self._u(o)
        return self
    def __imatmul__(self, o):
        self.n = self.n * 100 + self._u(o)
        return self


class Adder:
    def __init__(self, base):
        self.base = base

    def __call__(self, x, y=0):
        return self.base + x + y


def shape(text):
    out = []
    for word in text.split(" "):
        if word.startswith("0x"):
            i = 2
            while i < len(word) and word[i] in "0123456789abcdefABCDEF":
                i += 1
            out.append("ADDR" + word[i:])
        else:
            out.append(word)
    return " ".join(out)


# Basic creation, type selection, reuse, unhashability.
b = Box([1, 2, 3])
p = proxy(b)
print(type(p) is ProxyType, proxy(b) is p, getweakrefcount(b))
print(ProxyType.__hash__, CallableProxyType.__hash__)
try:
    hash(p)
except TypeError as e:
    print(e)

# Attribute, str, repr, bool, len, contains, subscript, iter, __reversed__.
print(p.v, str(p), shape(repr(p)), bool(p), len(p), 2 in p, 9 in p)
p.extra = 42
print(b.extra)
del p.extra
print(hasattr(b, "extra"))
print(p[1])
p[1] = 20
print(b.v)
del p[0]
print(b.v)
print(list(p), p.__reversed__().v)

# Empty truthiness.
ebox = Box([])
pe = proxy(ebox)
print(bool(pe), len(pe))

# Non-iterator next() message.
try:
    next(p)
except TypeError as e:
    print(e)

# Iterator proxy.
def gen():
    yield 10
    yield 20


g = gen()
pg = proxy(g)
print(next(pg), next(pg))
try:
    next(pg)
except StopIteration:
    print("StopIteration")

# Rich comparison with proxy on left, right, and both sides.
b1 = Box(1)
b2 = Box(2)
p1 = proxy(b1)
p2 = proxy(b2)
print(p1 == b1, p1 == p1, p1 == p2, p1 < p2, b1 < p2, p2 > b1)

# Numeric slots (unary, binary, ternary, in-place, int, index).
n1 = Num(10)
n2 = Num(3)
pn1 = proxy(n1)
pn2 = proxy(n2)
print((pn1 + pn2).n, (pn1 + 5).n, (5 + pn1).n, (pn1 - pn2).n, (pn1 * pn2).n)
print((pn1 // pn2).n, (pn1 % pn2).n, divmod(pn1, pn2), (pn1 ** pn2).n)
print(pow(pn1, pn2, 7).n)
n_neg = Num(-7)
print((-pn1).n, (+pn1).n, abs(proxy(n_neg)).n, (~pn1).n)
print((pn1 << pn2).n, (pn1 >> 1).n, (pn1 & pn2).n, (pn1 ^ pn2).n, (pn1 | pn2).n)
print((pn1 @ pn2).n, int(pn1), [10, 20, 30, 40][pn2])

m = Num(10)
pm = proxy(m)
pm += 5
pm -= 3
pm *= 2
pm //= 4
pm %= 5
pm **= 3
pm <<= 2
pm >>= 1
pm |= 3
pm ^= 1
pm &= 15
pm @= 7
print(m.n)

# CallableProxyType.
a = Adder(100)
ca = proxy(a)
print(type(ca) is CallableProxyType, callable(ca), callable(p))
print(ca(5), ca(5, y=7))
print(hasattr(ProxyType, "__bytes__"), hasattr(CallableProxyType, "__bytes__"))

# Callbacks and dead proxy behavior.
log = []
d = Box(99)
pd = proxy(d, lambda w: log.append(("dead", type(w) is ProxyType)))
del d
print(log, shape(repr(pd)))
for op in (
    lambda: str(pd),
    lambda: pd.v,
    lambda: setattr(pd, "v", 1),
    lambda: bool(pd),
    lambda: len(pd),
    lambda: 1 in pd,
    lambda: pd[0],
    lambda: iter(pd),
    lambda: next(pd),
    lambda: pd == 1,
    lambda: pd == pd,
    lambda: pd + 1,
    lambda: -pd,
):
    try:
        op()
    except ReferenceError as e:
        print(e)

da = Adder(1)
cda = proxy(da)
del da
try:
    cda(1)
except ReferenceError as e:
    print(e)

# proxy() argument checking.
for call in (
    lambda: proxy(),
    lambda: proxy(b, None, 3),
    lambda: proxy(b, callback=None),
):
    try:
        call()
    except TypeError as e:
        print(e)
