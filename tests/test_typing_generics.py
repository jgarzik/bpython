# Differential tests for types.GenericAlias, types.UnionType,
# type_subscript, _typing, and PEP 695 typing intrinsics.

import gc
import sys
import types
import _weakref as weakref
import _typing


def expect_exc(exc_type, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc_type as e:
        print(f"OK {exc_type.__name__}: {e}")
    else:
        raise AssertionError(f"expected {exc_type.__name__}")


# ---- 1. types module exports & built-in type subscripting ------------------

print("types exports:", types.GenericAlias, types.UnionType)
assert types.GenericAlias is type(list[int])
assert types.UnionType is type(int | str)

for alias in [
    list[int],
    dict[str, int],
    tuple[int, ...],
    tuple[()],
    tuple[int, str],
    set[int],
    frozenset[str],
    type[int],
    weakref.ref[object],
    enumerate[str],
    types.MappingProxyType[str, int],
    BaseExceptionGroup[ValueError],
    ExceptionGroup[KeyError],
]:
    print("alias:", repr(alias), alias.__origin__, alias.__args__)

# Custom __class_getitem__ and non-subscriptable types
class CustomSub:
    def __class_getitem__(cls, item):
        return (cls.__name__, item)

print("CustomSub:", CustomSub[int], CustomSub[int, str])

class BlockedSub:
    __class_getitem__ = None

expect_exc(TypeError, lambda: BlockedSub[int])
expect_exc(TypeError, lambda: str[int])
expect_exc(TypeError, lambda: int[int])

class MyMeta(type):
    pass

class MetaSub(metaclass=MyMeta):
    pass

expect_exc(TypeError, lambda: MyMeta[int])
expect_exc(TypeError, lambda: MetaSub[int])

class SubList(list):
    pass

print("SubList[int]:", repr(SubList[int]), SubList[int].__origin__ is SubList)

# ---- 2. GenericAlias construction, attributes, repr, hash, eq --------------

ga = types.GenericAlias(list, int)
assert ga == list[int]
assert ga != list[str]
assert not (ga != list[int])
assert hash(ga) == hash(list[int])
assert ga.__origin__ is list
assert ga.__args__ == (int,)
assert ga.__parameters__ == ()
assert ga.__unpacked__ is False
assert ga.__typing_unpacked_tuple_args__ is None

expect_exc(TypeError, types.GenericAlias)
expect_exc(TypeError, types.GenericAlias, list)
expect_exc(TypeError, types.GenericAlias, list, int, str)
expect_exc(TypeError, types.GenericAlias, origin=list, args=int)
expect_exc(TypeError, lambda: list[int] < list[str])

# List inside args (ParamSpec Callable-like repr)
ga_list = types.GenericAlias(list, ([int, str], bool))
print("ga_list:", repr(ga_list))

# User class repr includes module.qualname
class Outer:
    class Inner:
        pass

print("nested class:", repr(list[Outer.Inner]), repr(dict[str, Outer]))

# __call__ and __orig_class__
x = list[int]([1, 2, 3])
print("called list[int]:", x, type(x))

class Box:
    def __init__(self, val):
        self.val = val
    def __class_getitem__(cls, item):
        return types.GenericAlias(cls, item)

b = Box[int](99)
print("Box[int](99):", b.val, repr(b.__orig_class__))

# __getattr__ proxy & blocked attrs
assert list[int].append is list.append
assert list[int].__module__ == "builtins"
assert list[int].__origin__ is list
assert list[int].__class__ is types.GenericAlias
expect_exc(AttributeError, lambda: list[int].no_such_attr)

# __dir__ (looked up on GenericAlias, as __dir__ is not in attr_exceptions)
d = types.GenericAlias.__dir__(list[int])
assert "append" in d
for k in [
    "__origin__", "__args__", "__parameters__", "__unpacked__",
    "__typing_unpacked_tuple_args__", "__mro_entries__",
    "__reduce__", "__reduce_ex__", "__copy__", "__deepcopy__",
]:
    assert k in d, f"missing {k}"

# __mro_entries__ and subclassing a GenericAlias
class IntList(list[int]):
    pass

il = IntList([1, 2])
print("IntList:", il, IntList.__bases__, IntList.__orig_bases__)
assert list[int].__mro_entries__((list[int],)) == (list,)

# __instancecheck__ / __subclasscheck__
expect_exc(TypeError, isinstance, [1], list[int])
expect_exc(TypeError, issubclass, list, list[int])

# __iter__ / unpacking (*tuple[int, ...])
u_tup = (*tuple[int, str],)[0]
print("unpacked:", repr(u_tup), u_tup.__unpacked__,
      u_tup.__typing_unpacked_tuple_args__)
assert u_tup != tuple[int, str]
assert u_tup == (*tuple[int, str],)[0]
u_list = (*list[int],)[0]
print("unpacked list:", repr(u_list), u_list.__unpacked__,
      u_list.__typing_unpacked_tuple_args__)

it = iter(tuple[int, str])
print("iter type:", type(it), iter(it) is it)
r_it_before = it.__reduce__()
assert r_it_before[0] is iter and r_it_before[1] == (tuple[int, str],)
first = next(it)
print("next(it):", repr(first))
expect_exc(StopIteration, next, it)
r_it_after = it.__reduce__()
assert r_it_after[0] is iter and r_it_after[1] == ((),)

# __reduce__
red = list[int].__reduce__()
assert red == (types.GenericAlias, (list, (int,)))
red_star = u_tup.__reduce__()
assert red_star[0] is next and isinstance(red_star[1][0], type(it))

# Weakref & subclassing GenericAlias
ga_wr = list[int]
wr = weakref.ref(ga_wr)
assert wr() is ga_wr

class SubGA(types.GenericAlias):
    pass

sga = SubGA(list, int)
assert isinstance(sga, types.GenericAlias)
assert type(sga) is SubGA
assert sga == list[int]
assert repr(sga) == "list[int]"

# ---- 3. Parameter substitution on GenericAlias & UnionType -----------------

class FakeTV:
    def __init__(self, name):
        self.name = name
    def __repr__(self):
        return f"~{self.name}"
    def __typing_subst__(self, arg):
        return arg

T1 = FakeTV("T1")
T2 = FakeTV("T2")

g1 = list[T1]
assert g1.__parameters__ == (T1,)
assert g1[int] == list[int]

g2 = dict[T1, list[T2]]
assert g2.__parameters__ == (T1, T2)
print("g2[str, int]:", repr(g2[str, int]))
assert g2[str, int] == dict[str, list[int]]

g3 = dict[T1, T1]
assert g3.__parameters__ == (T1,)
assert g3[str] == dict[str, str]

# Unpacked tuple args in substitution
g4 = tuple[T1, T2]
print("g4[*tuple[int, str]]:", repr(g4[*tuple[int, str]]))
assert g4[*tuple[int, str]] == tuple[int, str]

# Errors in substitution
expect_exc(TypeError, lambda: list[int][str])
expect_exc(TypeError, lambda: g2[int])
expect_exc(TypeError, lambda: g2[int, str, float])

# UnionType with parameters
u_param = list[T1] | dict[T1, T2]
assert u_param.__parameters__ == (T1, T2)
print("u_param[int, str]:", repr(u_param[int, str]))
assert u_param[int, str] == (list[int] | dict[int, str])

# ---- 4. types.UnionType ----------------------------------------------------

u1 = int | str
u2 = str | int
print("u1:", repr(u1), u1.__args__, u1.__parameters__, u1.__module__)
assert type(u1) is types.UnionType
assert u1 == u2
assert not (u1 != u2)
assert hash(u1) == hash(u2)
assert u1 != (int | float)
assert (int | str | float).__args__ == (int, str, float)
assert (int | (str | float)).__args__ == (int, str, float)
assert (int | str | int).__args__ == (int, str)
assert (int | (str | int)).__args__ == (int, str)
assert (int | int) is int
assert (list[int] | list[int]) == list[int]
assert type(list[int] | list[int]) is types.GenericAlias

# None -> NoneType
un1 = int | None
un2 = None | int
print("un1:", repr(un1), un1.__args__)
print("un2:", repr(un2), un2.__args__)
assert un1 == un2
assert un1.__args__ == (int, type(None))
assert un2.__args__ == (type(None), int)
assert (un1 | None) == un1
assert (un1 | type(None)) == un1

# Invalid | operands
expect_exc(TypeError, lambda: int | 1)
expect_exc(TypeError, lambda: 1 | int)
expect_exc(TypeError, lambda: None | None)
expect_exc(TypeError, lambda: (int | str) < (int | float))
expect_exc(TypeError, types.UnionType)

# isinstance & issubclass with UnionType
assert isinstance(1, int | str) is True
assert isinstance("a", int | str) is True
assert isinstance(1.5, int | str) is False
assert isinstance(None, int | None) is True
assert isinstance(1, (int | str, float)) is True
assert isinstance(1, int | list[int]) is True
expect_exc(TypeError, isinstance, 1.5, int | list[int])
expect_exc(TypeError, isinstance, 1, list[int] | str)

assert issubclass(bool, int | str) is True
assert issubclass(float, int | str) is False
assert issubclass(type(None), int | None) is True
assert issubclass(int, (str | float, int)) is True
expect_exc(TypeError, issubclass, 1, int | str)
expect_exc(TypeError, issubclass, int, list[int] | str)
expect_exc(TypeError, issubclass, 1, list[int] | str)

# Union cannot be weakref'd or subclassed
expect_exc(TypeError, weakref.ref, int | str)
expect_exc(TypeError, type, "SubU", (types.UnionType,), {})

# ---- 5. _typing native module ----------------------------------------------

assert _typing._idfunc(123) == 123
obj = object()
assert _typing._idfunc(obj) is obj
try:
    _typing._idfunc()
except TypeError:
    print("OK _idfunc arity TypeError")
else:
    raise AssertionError("expected TypeError")

# TypeVar
tv = _typing.TypeVar("T")
print("tv:", repr(tv), tv.__name__, tv.__bound__, tv.__constraints__,
      tv.__covariant__, tv.__contravariant__, tv.__infer_variance__,
      tv.__module__)
assert tv.__reduce__() == "T"
assert weakref.ref(tv)() is tv
tv.custom_attr = 7
assert tv.custom_attr == 7

tv_co = _typing.TypeVar("Co", covariant=True)
tv_contra = _typing.TypeVar("Contra", contravariant=True)
tv_inf = _typing.TypeVar("Inf", infer_variance=True)
print("variances:", repr(tv_co), repr(tv_contra), repr(tv_inf))

tv_cons = _typing.TypeVar("C", int, str)
print("tv_cons:", repr(tv_cons), tv_cons.__constraints__)
tv_kw = _typing.TypeVar(name="Kw")
print("tv_kw:", repr(tv_kw), tv_kw.__name__, tv_kw.__covariant__)
tv_uni = _typing.TypeVar("\u03b1")
print("tv_uni:", repr(tv_uni), tv_uni.__name__)

expect_exc(TypeError, _typing.TypeVar)
expect_exc(TypeError, _typing.TypeVar, 123)
expect_exc(TypeError, _typing.TypeVar, "T", int)
try:
    _typing.TypeVar("T", name="U")
except TypeError:
    print("OK duplicate name TypeError")
else:
    raise AssertionError("expected TypeError")
expect_exc(TypeError, _typing.TypeVar, "T", bad_kw=1)
expect_exc(ValueError, _typing.TypeVar, "T", covariant=True,
           contravariant=True)
expect_exc(ValueError, _typing.TypeVar, "T", covariant=True,
           infer_variance=True)
expect_exc(TypeError, lambda: type("S", (_typing.TypeVar,), {}))
expect_exc(TypeError, tv.__mro_entries__, (tv,))

# ParamSpec, ParamSpecArgs, ParamSpecKwargs
ps = _typing.ParamSpec("P")
print("ps:", repr(ps), ps.__name__, ps.__bound__, ps.__covariant__,
      ps.__contravariant__, ps.__infer_variance__, ps.__module__)
ps_co = _typing.ParamSpec("PCo", covariant=True)
ps_contra = _typing.ParamSpec("PContra", contravariant=True)
ps_inf = _typing.ParamSpec("PInf", infer_variance=True)
print("ps variances:", repr(ps_co), repr(ps_contra), repr(ps_inf))
expect_exc(ValueError, _typing.ParamSpec, "P", covariant=True,
           contravariant=True)
expect_exc(ValueError, _typing.ParamSpec, "P", contravariant=True,
           infer_variance=True)
assert ps.__reduce__() == "P"
assert weakref.ref(ps)() is ps

pa = ps.args
pk = ps.kwargs
print("pa/pk:", repr(pa), repr(pk), pa.__origin__ is ps, pk.__origin__ is ps)
assert pa == ps.args
assert pk == ps.kwargs
assert pa != pk
assert pa == _typing.ParamSpecArgs(ps)
assert pk == _typing.ParamSpecKwargs(ps)
assert repr(_typing.ParamSpecArgs(123)) == "123.args"
assert repr(_typing.ParamSpecKwargs(123)) == "123.kwargs"
assert weakref.ref(pa)() is pa
assert weakref.ref(pk)() is pk
expect_exc(TypeError, ps.__mro_entries__, (ps,))
expect_exc(TypeError, pa.__mro_entries__, (pa,))
expect_exc(TypeError, pk.__mro_entries__, (pk,))

# TypeVarTuple
tvt = _typing.TypeVarTuple("Ts")
print("tvt:", repr(tvt), tvt.__name__, tvt.__module__)
assert tvt.__reduce__() == "Ts"
assert weakref.ref(tvt)() is tvt
expect_exc(TypeError, tvt.__typing_subst__, int)
expect_exc(TypeError, tvt.__mro_entries__, (tvt,))

# TypeAliasType
ta = _typing.TypeAliasType("MyInt", int)
print("ta:", repr(ta), ta.__name__, ta.__value__, ta.__type_params__,
      ta.__parameters__, ta.__module__)
assert ta.__reduce__() == "MyInt"
expect_exc(TypeError, lambda: ta[int])
expect_exc(TypeError, _typing.TypeAliasType, "Bad", int, type_params=None)
expect_exc(TypeError, weakref.ref, ta)

ta_gen = _typing.TypeAliasType("MyList", list[tv], type_params=(tv,))
print("ta_gen:", repr(ta_gen), ta_gen.__type_params__, ta_gen.__parameters__)
ta_sub = ta_gen[int]
print("ta_sub:", repr(ta_sub), ta_sub.__origin__ is ta_gen, ta_sub.__args__)
ta_union = ta | str
print("ta_union:", repr(ta_union), ta_union.__args__)
expect_exc(TypeError, isinstance, 1, ta | str)

# Generic bare instantiation
g_inst = _typing.Generic()
assert type(g_inst) is _typing.Generic

# ---- 6. PEP 695 syntax -----------------------------------------------------

# Non-generic type alias (lazy evaluation)
eval_count = 0
def bump():
    global eval_count
    eval_count += 1
    return int

type LazyAlias = bump()
assert eval_count == 0
assert isinstance(LazyAlias, _typing.TypeAliasType)
print("LazyAlias:", repr(LazyAlias), LazyAlias.__name__,
      LazyAlias.__type_params__, LazyAlias.__module__)
assert LazyAlias.__value__ is int
assert eval_count == 1
assert LazyAlias.__value__ is int
assert eval_count == 1

# Generic type alias with bound, constraints, TypeVarTuple, ParamSpec
bound_evals = 0
def make_bound():
    global bound_evals
    bound_evals += 1
    return int

type ComplexAlias[T: make_bound(), U: (int, str), *Ts, **P] = tuple[T, U]
assert bound_evals == 0
t_p, u_p, ts_p, p_p = ComplexAlias.__type_params__
print("PEP695 params:", repr(t_p), repr(u_p), repr(ts_p), repr(p_p))
assert isinstance(t_p, _typing.TypeVar)
assert isinstance(u_p, _typing.TypeVar)
assert isinstance(ts_p, _typing.TypeVarTuple)
assert isinstance(p_p, _typing.ParamSpec)
assert t_p.__infer_variance__ is True
assert p_p.__infer_variance__ is True
assert p_p.__bound__ is None
assert bound_evals == 0
assert t_p.__bound__ is int
assert bound_evals == 1
assert u_p.__constraints__ == (int, str)
print("ComplexAlias.__value__:", repr(ComplexAlias.__value__))
print("ComplexAlias[int, str]:", repr(ComplexAlias[int, str]))

# Recursive PEP 695 type alias
type Tree = int | list[Tree]
print("Tree:", repr(Tree), repr(Tree.__value__))
assert Tree.__value__ == (int | list[Tree])

# Generic function
def identity[T, *Ts, **P](x: T) -> T:
    return x

print("identity:", identity(42), len(identity.__type_params__),
      [repr(p) for p in identity.__type_params__])
assert identity.__type_params__[0].__name__ == "T"
assert identity.__type_params__[1].__name__ == "Ts"
assert identity.__type_params__[2].__name__ == "P"

# bool | int keeps both, int.__or__ still works for ints
assert (bool | int).__args__ == (bool, int)
assert (1 | 2) == 3
assert type.__or__(int, str) == (int | str)
assert hash(int | None) == hash(None | int)
assert ((int | str) | (float | bytes)).__args__ == (int, str, float, bytes)
assert ((list[int] | str) | list[int]) == (list[int] | str)

# ---- 7. Hooks into typing module (via controlled stub in sys.modules) ------

saved_typing = sys.modules.get("typing")
fake_typing = types.ModuleType("typing")

def _type_check(arg, msg):
    if isinstance(arg, int):
        raise TypeError(f"{msg} Got {arg!r}.")
    return arg

def _make_union(a, b):
    return ("union", a, b)

def _typevar_subst(self, arg):
    return arg

def _paramspec_subst(self, arg):
    return ("ps_subst", self.__name__, arg)

def _paramspec_prepare_subst(self, alias, args):
    return args

def _typevartuple_prepare_subst(self, alias, args):
    return (args,)

class _UnpackMarker:
    def __init__(self, target):
        self.target = target
        self.__typing_is_unpacked_typevartuple__ = True
    def __repr__(self):
        return f"*{self.target!r}"
    def __typing_prepare_subst__(self, alias, args):
        return self.target.__typing_prepare_subst__(alias, args)
    def __typing_subst__(self, arg):
        return arg

class _UnpackFactory:
    def __getitem__(self, item):
        return _UnpackMarker(item)

class _FakeTypingGA:
    def __init__(self, origin, params):
        self.__origin__ = origin
        self.__args__ = params
    def __mro_entries__(self, bases):
        return (_typing.Generic,)
    def __repr__(self):
        return f"FakeGA({self.__origin__.__name__}, {self.__args__!r})"

def _generic_class_getitem(cls, params):
    if not isinstance(params, tuple):
        params = (params,)
    return _FakeTypingGA(cls, params)

def _generic_init_subclass(cls, *args, **kwargs):
    cls._generic_inited = True

fake_typing._type_check = _type_check
fake_typing._make_union = _make_union
fake_typing._typevar_subst = _typevar_subst
fake_typing._paramspec_subst = _paramspec_subst
fake_typing._paramspec_prepare_subst = _paramspec_prepare_subst
fake_typing._typevartuple_prepare_subst = _typevartuple_prepare_subst
fake_typing.Unpack = _UnpackFactory()
fake_typing._GenericAlias = _FakeTypingGA
fake_typing._generic_class_getitem = _generic_class_getitem
fake_typing._generic_init_subclass = _generic_init_subclass

sys.modules["typing"] = fake_typing
try:
    # TypeVar with bound & union
    tb = _typing.TypeVar("TB", bound=int)
    assert tb.__bound__ is int
    expect_exc(TypeError, _typing.TypeVar, "BadB", bound=42)
    expect_exc(TypeError, _typing.TypeVar, "Both", int, str, bound=int)
    print("tb | str:", tb | str)
    print("str | tb:", str | tb)
    print("list[tb][int]:", repr(list[tb][int]))

    # ParamSpec | str and substitution
    ps2 = _typing.ParamSpec("P2", bound=int)
    assert ps2.__bound__ is int
    print("ps2 | str:", ps2 | str)
    print("list[ps2][int]:", repr(list[ps2][int]))

    # TypeVarTuple unpacking & substitution
    tvt2 = _typing.TypeVarTuple("Ts2")
    unpacked_tvt = (*tvt2,)
    print("unpacked tvt2:", repr(unpacked_tvt))
    tup_tvt = tuple[*tvt2]
    print("tuple[*tvt2][int, str]:", repr(tup_tvt[int, str]))

    # PEP 695 generic classes (plain, subclassing list, with *Ts)
    class GenA[T]:
        pass

    print("GenA:", GenA.__bases__, GenA.__type_params__, GenA._generic_inited)
    assert issubclass(GenA, _typing.Generic)
    print("GenA[int]:", repr(GenA[int]))

    class GenList[T](list[T]):
        pass

    gl = GenList([1, 2, 3])
    print("GenList:", gl, GenList.__bases__, GenList.__type_params__)
    assert isinstance(gl, list) and isinstance(gl, _typing.Generic)

    class GenVariadic[*Ts]:
        pass

    print("GenVariadic:", GenVariadic.__bases__, GenVariadic.__type_params__,
          GenVariadic.__orig_bases__)
    assert issubclass(GenVariadic, _typing.Generic)
finally:
    if saved_typing is None:
        sys.modules.pop("typing", None)
    else:
        sys.modules["typing"] = saved_typing

# ---- 8. GC cycle collection ------------------------------------------------

cyc_list = []
cyc_ga = types.GenericAlias(cyc_list, int)
cyc_list.append(cyc_ga)
wr_cyc = weakref.ref(cyc_ga)
del cyc_list, cyc_ga
gc.collect()
assert wr_cyc() is None
print("GC cycle collected: OK")
