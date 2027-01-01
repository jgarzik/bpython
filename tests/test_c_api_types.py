"""Types that C code makes from a PyType_Spec, and their slots, which are
callbacks of ctypes."""
import gc
import sys
import warnings
import weakref
from ctypes import PYFUNCTYPE, c_char_p, c_int, c_ssize_t, pythonapi

from c_types import (BASETYPE, BINARY, CALL, IMMUTABLE, INDEXED, INIT,
                     NO_INSTANCES, SET, SIZE, SLOTS, STATUS2, TERNARY, UNARY,
                     api, attempt, from_bases, from_spec, o, p, show, spec,
                     text, value_at)

print("plain types")
Plain = from_spec(spec("pack.mod.Plain", tp_doc=text("Plain(x)\n--\n\nDoc.")))
show(Plain)
print(Plain.__doc__, Plain.__text_signature__)
thing = Plain()
print(type(thing) is Plain, isinstance(thing, Plain))
attempt(Plain, 1)
attempt(setattr, thing, "x", 1)
attempt(weakref.ref, thing)
Plain.added = 5
print(thing.added)
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    NoModule = from_spec(spec("NoModule"))
    print(NoModule, [str(x.message) for x in w])
attempt(getattr, NoModule, "__module__")
Fixed = from_spec(spec("mod.Fixed", flags=IMMUTABLE))
show(Fixed)
attempt(setattr, Fixed, "x", 1)
attempt(type, "Sub", (Fixed,), {})
attempt(from_spec(spec("mod.Not", flags=NO_INSTANCES)))


class Child(Plain):
    pass


child = Child()
child.x = 1
print(child.x, Child.__mro__, weakref.ref(child)() is child)

print("life and death")

count = sys.getrefcount(Plain)
many = [Plain() for _ in range(10)]
print(sys.getrefcount(Plain) - count)
del many
print(sys.getrefcount(Plain) - count)
gone = weakref.ref(from_spec(spec("mod.Gone")))
gc.collect()
print(gone())

print("bases")
Str = from_bases(spec("mod.Str"), str)
show(Str)
print(Str(1) + "23", type(Str("a")), len(Str("abc")), {Str("k"): 1}["k"])
Int = from_spec(spec("mod.Int", tp_base=id(int)))
print(Int(5) + 1, Int(2**70), Int.__mro__)


class Left:
    left = 1


class Right:
    pass


Both = from_bases(spec("mod.Both"), (Left, Right))
print(Both.__mro__, Both().left, Both.__base__)
Error = from_bases(spec("mod.Error"), ValueError)
try:
    raise Error("text")
except ValueError as e:
    print(repr(e), e.args)

print("unary slots")


@UNARY
def shown(self):
    return f"<{type(self).__name__} shown>"


@UNARY
def as_text(self):
    return "text"


@SIZE
def hashed(self):
    return 42


@CALL
def called(self, args, kw):
    kw = value_at(kw)
    return type(self).__name__, args, kw


@PYFUNCTYPE(o, o, o, c_int)
def compared(a, b, op):
    if not isinstance(b, Base):
        return NotImplemented
    return op, type(b).__name__


Base = from_spec(spec("mod.Base", tp_repr=shown, tp_str=as_text,
                      tp_hash=hashed, tp_call=called,
                      tp_richcompare=compared))
print(sorted(vars(Base)))
x = Base()
print(repr(x), str(x), hash(x), x(1, 2), x(), x(1, k=2), {x: 1}[x])
print(x < x, x <= x, x == x, x != x, x > x, x >= x, x == 5, x != 5)
attempt(lambda: x < 5)


class Derived(Base):
    pass


class Override(Base):
    def __repr__(self):
        return "over " + super().__repr__()

    def __call__(self, *args):
        return "override", Base.__call__(self, *args)

    __hash__ = None


y = Derived()
z = Override()
print(repr(y), str(y), hash(y), y(3), y == x)
print(repr(z), str(z), z(3), z == x, Base.__repr__(z))
attempt(hash, z)
attempt(Base.__repr__, 5)
print(Base.__repr__, repr(x.__str__).split(" at ")[0])
Second = from_bases(spec("mod.Second", tp_repr=UNARY(lambda self: "second")),
                    Base)
second = Second()
print(repr(second), Base.__repr__(second), super(Second, second).__repr__(),
      str(second), second == x)

Compared = from_spec(spec("mod.Compared", tp_richcompare=compared))
print(vars(Compared)["__hash__"], Compared() == 1)
attempt(hash, Compared())
Blocked = from_spec(spec("mod.Blocked",
                         tp_hash=pythonapi.PyObject_HashNotImplemented))
print(vars(Blocked)["__hash__"])
attempt(hash, Blocked())
Itself = from_spec(spec("mod.Itself", tp_iter=pythonapi.PyObject_SelfIter))
itself = Itself()
print(itself.__iter__() is itself)
attempt(iter, itself)

print("errors from slots")

# A callback cannot let an exception out, but these functions fail for all
# that is no dict.
Failing = from_spec(spec("mod.Failing", tp_hash=pythonapi.PyDict_Size,
                         tp_repr=pythonapi.PyDict_Copy))
for f in hash, repr, str:
    try:
        f(Failing())
    except SystemError as e:
        print(f.__name__, str(e).split(": ")[-1])
Quiet = from_spec(spec("mod.Quiet", tp_hash=SIZE(lambda self: -2)))
print(hash(Quiet()))

print("iteration")
left = {}


@UNARY
def itself(self):
    return self


def new_reference(v):
    api("Py_IncRef", None, o)(v)
    return id(v)


names = ["name"]


@PYFUNCTYPE(p, p)
def following_name(self):
    left[self] = left.get(self, 2) - 1
    return new_reference(names) if left[self] >= 0 else None


Names = from_spec(spec("mod.Names", tp_iter=itself,
                       tp_iternext=following_name))
it = Names()
print(next(it) is names, list(it) == [names], list(it))
attempt(next, it)
print(next(it, "end"), sorted(vars(Names)))
it = Names()
attempt(it.__next__)
attempt(it.__next__)
attempt(it.__next__)

print("attributes")


# Passing `self` as an object would look up its __class__, without an end.
@PYFUNCTYPE(o, p, o)
def look_up(self, name):
    if name.startswith("made_"):
        return name.upper()
    return generic_get(self, name)


@SET
def store(self, name, value):
    print("  store", name, value_at(value))
    return 0


@PYFUNCTYPE(o, o, c_char_p)
def look_up_text(self, name):
    return name


@PYFUNCTYPE(c_int, o, c_char_p, p)
def store_text(self, name, value):
    print("  store", name, value_at(value))
    return 0


generic_get = api("PyObject_GenericGetAttr", o, p, o)
Dynamic = from_spec(spec("mod.Dynamic", tp_getattro=look_up,
                         tp_setattro=store))
d = Dynamic()
print(d.made_it, d.__class__, sorted(vars(Dynamic)))
d.x = "v"
del d.x
OldStyle = from_spec(spec("mod.OldStyle", tp_getattr=look_up_text,
                          tp_setattr=store_text))
d = OldStyle()
print(d.anything, sorted(vars(OldStyle)))
d.x = "v"
del d.x


class NewStyle(OldStyle):
    pass


NewStyle().x = 1

print("descriptors")

Bound = from_spec(spec("mod.Bound", tp_descr_get=PYFUNCTYPE(o, o, p, p)(
    lambda self, a, b: (value_at(a) is holder, value_at(b))), tp_descr_set=SET(
    lambda self, a, v: print("  set", a is holder, value_at(v)) or 0)))


class Holder:
    b = Bound()


holder = Holder()
print(holder.b, Holder.b)
holder.b = "v"
del holder.b

print("numbers")


def binary(name):
    def f(a, b):
        return name, type(a).__name__, type(b).__name__
    return BINARY(f)


def ternary(name):
    def f(a, b, c):
        return name, type(a).__name__, type(b).__name__, c
    return TERNARY(f)


def unary(name, result):
    return UNARY(lambda a: result)


operators = {n: binary(n) for n in SLOTS if n.startswith("nb_")
             and n.split("_")[-1] in ("add", "subtract", "multiply",
                                      "remainder", "divmod", "lshift",
                                      "rshift", "and", "xor", "or", "divide")}
operators["nb_matrix_multiply"] = binary("nb_matrix_multiply")
operators["nb_inplace_matrix_multiply"] = binary("nb_inplace_matrix_multiply")
Number = from_spec(spec(
    "mod.Number", **operators, nb_power=ternary("nb_power"),
    nb_inplace_power=ternary("nb_inplace_power"),
    nb_negative=unary("neg", "neg"), nb_positive=unary("pos", "pos"),
    nb_absolute=unary("abs", "abs"), nb_invert=unary("invert", "invert"),
    nb_int=unary("int", 7), nb_index=unary("index", 2),
    nb_float=unary("float", 1.5), nb_bool=PYFUNCTYPE(c_int, o)(lambda a: 0)))
n = Number()
print(n + 1, 1 + n, n - n, n * 1, n % 1, divmod(n, 1), n << 1, n >> 1)
print(n & 1, n ^ 1, 1 | n, n // 1, n / 1, n @ 1, n ** 1, pow(n, 1, 2), 1 ** n)
print(-n, +n, abs(n), ~n, int(n), float(n), bool(n), [1, 2, 3][n], range(9)[n])
for op in "+ - * % << >> & ^ | // / @ **".split():
    space = {"m": n}
    exec(f"m {op}= 1", space)
    print(space["m"], end=" ")
print()
print(len(vars(Number)), Number.__add__(n, 5), n.__radd__(5), n.__pow__(2, 3))


class Reflected(Number):
    def __radd__(self, other):
        return "radd"


print(n + Reflected(), Reflected() + 1)

print("sequences and mappings")


@PYFUNCTYPE(c_int, o, c_ssize_t, p)
def assign_item(self, i, value):
    print("  item", i, value_at(value))
    return 0


@SET
def assign_key(self, key, value):
    print("  key", key, value_at(value))
    return 0


@INDEXED
def item(self, i):
    return f"item {i}"


Sequence = from_spec(spec(
    "mod.Sequence", sq_length=SIZE(lambda self: 3), sq_item=item,
    sq_ass_item=assign_item, sq_contains=STATUS2(lambda self, v: v == 1),
    sq_concat=binary("concat"),
    sq_repeat=INDEXED(lambda self, n: ("times", n)),
    sq_inplace_concat=binary("iconcat"),
    sq_inplace_repeat=INDEXED(lambda self, n: ("itimes", n))))
s = Sequence()
print(len(s), s[0], s[-1], 1 in s, 2 in s, s + s, s * 2, 3 * s, bool(s))
print(sorted(vars(Sequence)))
s[1] = "v"
s[-1] = "v"
del s[0]
u = s
u += s
print(u)
u = s
u *= 4
print(u)
Mapping = from_spec(spec(
    "mod.Mapping", mp_length=SIZE(lambda self: 0),
    mp_subscript=BINARY(lambda self, key: ("at", key)),
    mp_ass_subscript=assign_key))
m = Mapping()
print(len(m), m["a"], m[1:2], bool(m))
m["k"] = "v"
del m["k"]
attempt(lambda: 1 in s)

print("construction")
kept_args = []


@INIT
def set_up(self, args, kw):
    kept_args.append((type(self).__name__, args, value_at(kw)))
    return 0


@CALL
def construct(cls, args, kw):
    return cls.__name__, args, value_at(kw)


Made = from_spec(spec("mod.Made", tp_new=pythonapi.PyType_GenericNew,
                      tp_init=set_up))
print(type(Made(1, a=2)), type(Made()), kept_args, sorted(vars(Made)))
print(type(Made.__new__).__name__, type(Made.__new__(Made, 5)))
attempt(Made.__new__, int)
Other = from_spec(spec("mod.Other", tp_new=construct))
print(Other(1), Other(b=2))


class Under(Made):
    def __init__(self, *args):
        super().__init__("from", *args)


Under(9)
print(kept_args[-1])
