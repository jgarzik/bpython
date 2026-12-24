"""Comprehensive differential tests for the native _abc module."""

import _abc
import abc
import collections.abc as cabc
import gc
import io
import weakref

# 1. Native _abc is active and matches CPython 3.12 module surface.
print("dict(_abc):", sorted(_abc.__dict__))
print("doc:", repr(_abc.__doc__))


class Base(abc.ABC):
    pass


print("uses _abc_impl:", hasattr(Base, "_abc_impl"),
      not hasattr(Base, "_abc_registry"))
impl = Base._abc_impl
data_cls = type(impl)
print("data_cls:", data_cls.__module__, data_cls.__name__)
print("data_cls doc:", repr(data_cls.__doc__))
print("data public attrs:",
      [a for a in sorted(data_cls.__dict__) if not a.startswith("__")])

# _abc_data is instantiable and non-subclassable.
fresh_data = data_cls()
fresh_data2 = data_cls(1, 2)
print("data_cls():", type(fresh_data) is data_cls,
      type(fresh_data2) is data_cls)
try:
    class BadSub(data_cls):
        pass
except TypeError as e:
    print("subclass _abc_data:", type(e).__name__)


# _get_impl error cases.
try:
    _abc._get_dump(object)
except AttributeError as e:
    print("no _abc_impl:", type(e).__name__)


class BadImpl:
    _abc_impl = "not_abc_data"


for fn in (_abc._get_dump, _abc._reset_caches, _abc._reset_registry):
    try:
        fn(BadImpl)
    except TypeError as e:
        print(fn.__name__, "bad impl:", type(e).__name__, str(e))


# 2. Global cache token semantics.
t0 = _abc.get_cache_token()
print("token is int:", type(t0) is int, t0 >= 0)


class Alpha(abc.ABC):
    pass


class Beta(abc.ABC):
    pass


class SubAlpha(Alpha):
    pass


class Virt1:
    pass


class Virt2:
    pass


# Self-registration and real-subclass registration are no-ops.
t_before = _abc.get_cache_token()
print("self reg:", Alpha.register(Alpha) is Alpha)
print("real sub reg:", Alpha.register(SubAlpha) is SubAlpha)
print("noop token delta:", _abc.get_cache_token() - t_before)

# Virtual registration increments the global token by 1.
print("virt reg:", Alpha.register(Virt1) is Virt1)
t_after = _abc.get_cache_token()
print("virt token delta:", t_after - t_before)

# Re-registering an already registered class is a no-op.
Alpha.register(Virt1)
print("rereg token delta:", _abc.get_cache_token() - t_after)

# _reset_caches and _reset_registry do not change the token.
_abc._reset_caches(Alpha)
_abc._reset_registry(Alpha)
print("reset token delta:", _abc.get_cache_token() - t_after)


# 3. _abc_init: abstract methods, inheritance, non-type, update_abstractmethods.
class AbstractA(abc.ABC):
    @abc.abstractmethod
    def foo(self):
        pass

    @abc.abstractmethod
    def bar(self):
        pass


class AbstractB(AbstractA):
    def foo(self):
        return "foo"


class ConcreteC(AbstractB):
    def bar(self):
        return "bar"


print("AbstractA:", sorted(AbstractA.__abstractmethods__))
print("AbstractB:", sorted(AbstractB.__abstractmethods__))
print("ConcreteC:", sorted(ConcreteC.__abstractmethods__))
print("ConcreteC():", ConcreteC().foo(), ConcreteC().bar())

for cls in (AbstractA, AbstractB):
    try:
        cls()
    except TypeError as e:
        print(cls.__name__, "instantiate:",
              str(e).startswith("Can't instantiate abstract class"))


# update_abstractmethods dynamically clears/sets abstractness.
class Dynamic(abc.ABC):
    @abc.abstractmethod
    def work(self):
        pass


Dynamic.work = lambda self: "done"
abc.update_abstractmethods(Dynamic)
print("Dynamic after update:", sorted(Dynamic.__abstractmethods__),
      Dynamic().work())


# _abc_init on a non-type object.
class PlainObj:
    __bases__ = ()


p = PlainObj()
_abc._abc_init(p)
print("non-type init:", p.__abstractmethods__,
      len(_abc._get_dump(p)[0]), len(_abc._get_dump(p)[1]),
      len(_abc._get_dump(p)[2]))


class BadBases:
    __bases__ = [object]


try:
    _abc._abc_init(BadBases())
except TypeError as e:
    print("bad __bases__:", type(e).__name__, str(e))


# 4. __abc_tpflags__ and PEP 634 pattern matching.
try:
    class BothFlags(abc.ABC):
        __abc_tpflags__ = (1 << 5) | (1 << 6)
except TypeError as e:
    print("both tpflags:", type(e).__name__, str(e))


class NonIntFlags(abc.ABC):
    __abc_tpflags__ = "ignored"


print("NonIntFlags popped:", not hasattr(NonIntFlags, "__abc_tpflags__"))


def match_kind(x):
    match x:
        case [*_]:
            return "seq"
        case {}:
            return "map"
        case _:
            return "other"


class RegMap:
    pass


class RegMapChild(RegMap):
    pass


cabc.Mapping.register(RegMap)


class RegMapLater(RegMap):
    pass


class RegSeq:
    pass


class RegSeqChild(RegSeq):
    pass


cabc.Sequence.register(RegSeq)
print("match kinds:",
      match_kind(RegMap()), match_kind(RegMapChild()),
      match_kind(RegMapLater()), match_kind(RegSeq()),
      match_kind(RegSeqChild()))


# 5. _abc_register error handling and deep virtual chains.
try:
    Alpha.register(123)
except TypeError as e:
    print("reg non-type:", type(e).__name__, str(e))


class ChainA(abc.ABC):
    pass


class ChainB(abc.ABC):
    pass


class ChainC:
    pass


class ChainD(ChainC):
    pass


ChainA.register(ChainB)
ChainB.register(ChainC)
print("deep chain:", issubclass(ChainD, ChainA), isinstance(ChainD(), ChainA))

try:
    ChainB.register(ChainA)
except RuntimeError as e:
    print("cycle:", type(e).__name__, str(e))


# 6. Negative cache invalidation on registration.
class NegABC(abc.ABC):
    pass


class Late:
    pass


print("before reg:", issubclass(Late, NegABC), isinstance(Late(), NegABC))
reg, pos, neg, ver0 = _abc._get_dump(NegABC)
print("in neg cache:", weakref.ref(Late) in neg)
NegABC.register(Late)
print("after reg:", issubclass(Late, NegABC), isinstance(Late(), NegABC))
reg, pos, neg, ver1 = _abc._get_dump(NegABC)
print("in reg after:", weakref.ref(Late) in reg, "ver advanced:", ver1 >= ver0)


# 7. _abc_subclasscheck: __subclasshook__, __subclasses__, errors.
try:
    _abc._abc_subclasscheck(Alpha, 42)
except TypeError as e:
    print("subcheck non-type:", type(e).__name__, str(e))


class HookABC(abc.ABC):
    @classmethod
    def __subclasshook__(cls, C):
        if cls is HookABC:
            if getattr(C, "FORCE", None) is True:
                return True
            if getattr(C, "FORCE", None) is False:
                return False
        return NotImplemented


class HookYes:
    FORCE = True


class HookNo(HookABC):
    FORCE = False


class HookSub(HookABC):
    pass


print("hook True/False/Sub:",
      issubclass(HookYes, HookABC),
      issubclass(HookNo, HookABC),
      issubclass(HookSub, HookABC))
# Verify caches hold the hook results on repeated queries.
print("hook cached:",
      issubclass(HookYes, HookABC),
      issubclass(HookNo, HookABC))


class BadHookABC(abc.ABC):
    @classmethod
    def __subclasshook__(cls, C):
        return "invalid"


try:
    issubclass(int, BadHookABC)
except AssertionError as e:
    print("bad hook:", type(e).__name__, str(e))


# 8. _abc_instancecheck: spoofed __class__ (both directions) and errors.
class InstABC(abc.ABC):
    pass


class RealSub(InstABC):
    pass


class SpoofRealSub(InstABC):
    @property
    def __class__(self):
        return int


class SpoofFake:
    @property
    def __class__(self):
        return RealSub


class SpoofBad:
    @property
    def __class__(self):
        return 999


print("spoof real sub:", isinstance(SpoofRealSub(), InstABC))
print("spoof fake:", isinstance(SpoofFake(), InstABC))
try:
    isinstance(SpoofBad(), InstABC)
except TypeError as e:
    print("spoof non-type:", type(e).__name__, str(e))


# 9. _get_dump shallow copies, _reset_caches, _reset_registry, weakref GC.
class DumpABC(abc.ABC):
    pass


class Stay:
    pass


DumpABC.register(Stay)
issubclass(Stay, DumpABC)
issubclass(int, DumpABC)
r1, p1, n1, v1 = _abc._get_dump(DumpABC)
r1.clear()
p1.clear()
n1.clear()
r2, p2, n2, v2 = _abc._get_dump(DumpABC)
print("dump shallow copy:", len(r2) == 1, len(n2) == 1)

# Reset caches preserves registry.
_abc._reset_caches(DumpABC)
r3, p3, n3, _ = _abc._get_dump(DumpABC)
print("after _reset_caches:", len(r3), len(p3), len(n3),
      issubclass(Stay, DumpABC))

# Reset registry + caches removes virtual subclass.
_abc._reset_registry(DumpABC)
_abc._reset_caches(DumpABC)
r4, p4, n4, _ = _abc._get_dump(DumpABC)
print("after _reset_registry:", len(r4), len(p4), len(n4),
      issubclass(Stay, DumpABC))

# _dump_registry prints without error.
buf = io.StringIO()
DumpABC._dump_registry(file=buf)
out = buf.getvalue()
print("_dump_registry lines:",
      "Class:" in out, "Inv. counter:" in out,
      "_abc_registry:" in out, "_abc_cache:" in out,
      "_abc_negative_cache:" in out, "_abc_negative_cache_version:" in out)

# Weakref destroy callback removes dead classes from registry & caches!
class WeakABC(abc.ABC):
    pass


def exercise_weak():
    class TempReg:
        pass

    class TempRegSub(TempReg):
        pass

    class TempNeg:
        pass

    WeakABC.register(TempReg)
    assert issubclass(TempRegSub, WeakABC)
    assert not issubclass(TempNeg, WeakABC)
    r, p, n, _ = _abc._get_dump(WeakABC)
    print("before gc:", len(r), len(p), len(n))
    return weakref.ref(TempReg), weakref.ref(TempRegSub), weakref.ref(TempNeg)


w1, w2, w3 = exercise_weak()
gc.collect()
r, p, n, _ = _abc._get_dump(WeakABC)
print("after gc:", w1() is None, w2() is None, w3() is None,
      len(r), len(p), len(n))

# 10. Extra edge cases: bad __subclasses__, bad items(), mutating ns,
# deprecated abstract decorators, custom __subclasscheck__ truthy return.
class BadSubclassesMeta(abc.ABCMeta):
    def __subclasses__(cls):
        return (object,)


class BadSubclassesABC(metaclass=BadSubclassesMeta):
    pass


try:
    issubclass(int, BadSubclassesABC)
except TypeError as e:
    print("bad __subclasses__:", type(e).__name__, str(e))


class NonIterItemsDict:
    def items(self):
        return [42]


class NonIterItemsObj:
    __slots__ = ()
    __bases__ = ()

    @property
    def __dict__(self):
        return NonIterItemsDict()


try:
    _abc._abc_init(NonIterItemsObj())
except TypeError as e:
    print("non-iter item:", type(e).__name__, str(e))


class BadLenItemsDict:
    def items(self):
        return [("a", 1, 2)]


class BadLenItemsObj:
    __slots__ = ()
    __bases__ = ()

    @property
    def __dict__(self):
        return BadLenItemsDict()


try:
    _abc._abc_init(BadLenItemsObj())
except TypeError as e:
    print("bad-len item:", type(e).__name__, str(e))


class MutatingDescriptor:
    def __init__(self, target):
        self.target = target

    @property
    def __isabstractmethod__(self):
        self.target["extra"] = 123
        return True


class MutatingObj:
    __bases__ = ()


m = MutatingObj()
m.__dict__["x"] = MutatingDescriptor(m.__dict__)
_abc._abc_init(m)
print("mutating ns:", sorted(m.__abstractmethods__), m.__dict__["extra"])


class LegacyAbstracts(abc.ABC):
    @abc.abstractclassmethod
    def cm(cls):
        pass

    @abc.abstractstaticmethod
    def sm():
        pass

    @abc.abstractproperty
    def pr(self):
        pass


print("legacy abstracts:", sorted(LegacyAbstracts.__abstractmethods__))


class TruthyMeta(abc.ABCMeta):
    def __subclasscheck__(cls, sub):
        return "yes" if sub is int else False


class TruthyABC(metaclass=TruthyMeta):
    pass


class SpoofInt:
    @property
    def __class__(self):
        return int


print("truthy custom subclasscheck:",
      _abc._abc_instancecheck(TruthyABC, SpoofInt()))


# 11. Argument count checks.
for fn, bad_args in (
    (_abc.get_cache_token, (1,)),
    (_abc._abc_init, ()),
    (_abc._abc_init, (Alpha, 1)),
    (_abc._get_dump, ()),
    (_abc._reset_caches, ()),
    (_abc._reset_registry, ()),
    (_abc._abc_register, (Alpha,)),
    (_abc._abc_instancecheck, (Alpha,)),
    (_abc._abc_subclasscheck, (Alpha,)),
):
    try:
        fn(*bad_args)
    except TypeError:
        print(fn.__name__, len(bad_args), "TypeError")
