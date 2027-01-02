# sorted, sum, min, max, all, any, chr, ord, bin/oct/hex, divmod, pow,
# round, globals, locals, vars and iter() with a sentinel.
import sys

print(sorted([3, 1, 2]), sorted("bca"), sorted((2, 1), reverse=True))
print(sorted(["bb", "a", "ccc"], key=len), sorted([], key=None))
try:
    sorted()
except TypeError as e:
    print(e)
try:
    sorted([1], [2])
except TypeError as e:
    print(e)
try:
    sorted([1, "a"])
except TypeError as e:
    print(e)

print(all([]), all([1, 2]), all([1, 0]), any([]), any([0, 3]), any([0, 0]))
try:
    all(5)
except TypeError as e:
    print(e)

print(sum([1, 2, 3]), sum([], 10), sum([1, 2], start=5), sum(range(101)))
print(sum([[1], [2]], []), sum([2 ** 70, 1]))
for bad in ("",):
    try:
        sum([], bad)
    except TypeError as e:
        print(e)
try:
    sum([1, "a"])
except TypeError as e:
    print(e)
try:
    sum()
except TypeError as e:
    print(e)

print(min(3, 1, 2), max(3, 1, 2), min([4, 5]), max("abc"))
print(min([], default=7), max([], default=None), min(1, 2, key=lambda x: -x))
print(max(["a", "bbb", "cc"], key=len), min([(2, "x"), (1, "y")]))
print(max([1, True]), min([True, 1]))
for call in (lambda: min(), lambda: max([]), lambda: min(1, 2, default=3),
             lambda: max(1, 2, bogus=1), lambda: min(5), lambda: max(1, "a")):
    try:
        call()
    except (TypeError, ValueError) as e:
        print(type(e).__name__, e)

print(chr(65), chr(0x10FFFF) == "\U0010ffff", ord("a"), ord("\u20ac"), ord(b"A"))
for call in (lambda: chr(-1), lambda: chr(0x110000), lambda: chr(2 ** 40),
             lambda: chr("a"), lambda: ord("ab"), lambda: ord(""),
             lambda: ord(5)):
    try:
        call()
    except (TypeError, ValueError, OverflowError) as e:
        print(type(e).__name__, e)

print(bin(5), bin(-5), bin(0), oct(8), oct(-9), hex(255), hex(-255), hex(2 ** 70))
print(bin(True), hex(False))
try:
    hex("a")
except TypeError as e:
    print(e)

print(divmod(7, 2), divmod(-7, 2), divmod(7, -2), divmod(2 ** 70, 3))
try:
    divmod(1, 0)
except ZeroDivisionError as e:
    print(e)
try:
    divmod(1)
except TypeError as e:
    print(e)

print(pow(2, 10), pow(2, 10, 1000), pow(base=2, exp=3), pow(2, 3, mod=5))
print(pow(3, -1, 7), pow(2, 100))
try:
    pow(2)
except TypeError as e:
    print(e)

print(round(5), round(15, -1), round(25, -1), round(-15, -1), round(True))
try:
    round("a")
except TypeError as e:
    print(e)

g = globals()
print(type(g).__name__, g["__name__"], g is globals())
def f(a, b=2):
    c = a + b
    return sorted(locals().items())
print(f(1))
class C:
    def __init__(self):
        self.x = 1
print(vars(C()), "__init__" in vars(C), vars() is globals())
try:
    vars(5)
except TypeError as e:
    print(e)

box = [3, 2, 1, 0]
print(list(iter(box.pop, 1)), box)
try:
    iter(5, 1)
except TypeError as e:
    if sys.implementation.name == "cpython" and sys.version_info < (3, 12, 10):
        assert str(e) == "iter(object, sentinel): object must be callable"
    else:
        assert str(e) == "iter(v, w): v must be callable"
else:
    raise AssertionError("iter accepted a non-callable")
