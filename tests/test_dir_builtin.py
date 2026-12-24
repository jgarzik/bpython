import sys

ModuleType = type(sys)

# ---- 0-arg dir(): module, function, closure, class body ----

_mod_sentinel_z = 1
_mod_sentinel_a = 2
mod_dir = dir()
assert isinstance(mod_dir, list)
assert mod_dir == sorted(mod_dir)
assert "_mod_sentinel_a" in mod_dir
assert "_mod_sentinel_z" in mod_dir
assert "__name__" in mod_dir


def test_func_and_closure():
    def f(p2, p1):
        local_z = 10
        local_a = 20
        deleted = 30
        del deleted
        if False:
            never_bound = 40
        return dir()

    assert f(1, 2) == ["local_a", "local_z", "p1", "p2"]

    def outer(x):
        y = 1
        z = 2
        del z

        def inner(a):
            b = x
            return dir()

        return inner(10), dir()

    inner_d, outer_d = outer(5)
    assert inner_d == ["a", "b", "x"]
    assert outer_d == ["inner", "x", "y"]


def test_class_body():
    class InBody:
        z_attr = 1
        a_attr = 2
        captured = dir()

    assert InBody.captured == sorted(InBody.captured)
    assert "a_attr" in InBody.captured
    assert "z_attr" in InBody.captured
    assert "__qualname__" in InBody.captured

    # Custom __prepare__ mapping with custom keys()
    class MyMap(dict):
        def keys(self):
            return ("k2", "k1")

    class PrepMeta(type):
        @classmethod
        def __prepare__(mcls, name, bases):
            return MyMap()

    class WithPrep(metaclass=PrepMeta):
        v = 1
        captured = dir()

    assert WithPrep.captured == ["k1", "k2"]


# ---- dir(obj) and object.__dir__(obj) ----


def test_object_dir():
    class Base:
        base_v = 1
        shared = "base"

        def base_m(self):
            pass

    class Sub(Base):
        sub_v = 2
        shared = "sub"

        def sub_m(self):
            pass

    obj = Sub()
    obj.inst_z = 3
    obj.inst_a = 4
    obj.shared = "inst"

    raw = object.__dir__(obj)
    assert isinstance(raw, list)
    assert raw.count("shared") == 1
    assert raw.count("__init__") == 1
    assert raw.count("__class__") == 1

    d = dir(obj)
    assert d == sorted(raw)
    for name in ("base_v", "base_m", "sub_v", "sub_m", "inst_a", "inst_z",
                 "shared", "__class__", "__dir__", "__init__"):
        assert name in d

    # Builtin instances
    assert "upper" in dir("abc")
    assert "append" in dir([])
    assert "items" in dir({})
    assert "bit_length" in dir(42)
    assert "__bool__" in dir(None)

    # Slotted class (no __dict__)
    class Slotted:
        __slots__ = ("slot_b", "slot_a")

    s = Slotted()
    s.slot_a = 1
    ds = dir(s)
    assert ds == sorted(ds)
    assert "slot_a" in ds and "slot_b" in ds
    assert "__dict__" not in ds


def test_object_dir_custom_dict_and_class():
    class DictSub(dict):
        def keys(self):
            return ["ignored_override"]

    class CustomDictObj:
        @property
        def __dict__(self):
            return DictSub(real_k=1)

    d = object.__dir__(CustomDictObj())
    assert "real_k" in d
    assert "ignored_override" not in d

    # Non-dict __dict__ is silently skipped by object.__dir__
    class NonDictObj:
        @property
        def __dict__(self):
            return [1, 2, 3]

    assert "__dir__" in object.__dir__(NonDictObj())

    # __dict__ raising non-AttributeError propagates
    class RaisingDictObj:
        @property
        def __dict__(self):
            raise ValueError("dict boom")

    try:
        object.__dir__(RaisingDictObj())
        assert False, "expected ValueError"
    except ValueError as e:
        assert str(e) == "dict boom"

    # object.__dir__(cls) skips mappingproxy __dict__ and walks type
    class Sample:
        sample_only = 1

    od_cls = object.__dir__(Sample)
    assert "sample_only" not in od_cls
    assert "__subclasses__" in od_cls

    # Custom __class__
    class Target:
        target_attr = 1

    class RedirectClass:
        @property
        def __class__(self):
            return Target

    assert "target_attr" in object.__dir__(RedirectClass())

    class NonTypeClass:
        @property
        def __class__(self):
            return 42

    assert object.__dir__(NonTypeClass()) == []

    # Fake class object with __dict__ and __bases__ (tuple & list)
    class FakeBox:
        pass

    fb = FakeBox()
    fb.fake_base_attr = 1
    fb.__bases__ = ()

    fc = FakeBox()
    fc.fake_cls_attr = 2
    fc.__bases__ = [fb]

    class FakeInst:
        @property
        def __class__(self):
            return fc

    fd = object.__dir__(FakeInst())
    assert "fake_cls_attr" in fd and "fake_base_attr" in fd


# ---- dir(cls) and type.__dir__(cls) ----


def test_type_dir():
    class Meta(type):
        meta_attr = 1

        def meta_method(cls):
            pass

    class Base:
        base_attr = 10
        dup = 1

    class Sub(Base, metaclass=Meta):
        sub_attr = 20
        dup = 2

    td = type.__dir__(Sub)
    assert isinstance(td, list)
    assert td.count("dup") == 1
    assert "base_attr" in td
    assert "sub_attr" in td
    assert "meta_attr" not in td
    assert "meta_method" not in td
    assert "__subclasses__" not in td

    dc = dir(Sub)
    assert dc == sorted(td)
    assert "meta_attr" not in dc

    assert "__dir__" in type.__dir__(type)
    assert "__subclasses__" in type.__dir__(type)
    assert "__dir__" in type.__dir__(object)
    assert "__subclasses__" not in type.__dir__(object)

    # type.__dir__ rejects non-types
    for bad in (123, "abc", Sub()):
        try:
            type.__dir__(bad)
            assert False, "expected TypeError"
        except TypeError:
            pass

    # Metaclass overriding __dir__ applies to class, not instances
    class MetaDir(type):
        def __dir__(cls):
            return ("zeta", "alpha")

    class WithMetaDir(metaclass=MetaDir):
        x = 1

    assert dir(WithMetaDir) == ["alpha", "zeta"]
    assert "zeta" not in dir(WithMetaDir())
    assert "x" in dir(WithMetaDir())

    # Metaclass overriding __bases__
    class HideBasesMeta(type):
        @property
        def __bases__(cls):
            return ()

    class Hidden(Base, metaclass=HideBasesMeta):
        own = 1

    hd = type.__dir__(Hidden)
    assert "own" in hd
    assert "base_attr" not in hd


# ---- dir(mod) and module.__dir__(mod) ----


def test_module_dir():
    m = ModuleType("demo_mod")
    m.zebra = 1
    m.apple = 2
    raw = m.__dir__()
    assert isinstance(raw, list)
    assert "zebra" in raw and "apple" in raw and "__name__" in raw
    assert "__init__" not in raw
    assert dir(m) == sorted(raw)

    # Builtin sys module
    ds = dir(sys)
    assert ds == sorted(ds)
    assert "path" in ds and "modules" in ds
    assert "__init__" not in ds

    # Module with custom __dir__ in __dict__
    m2 = ModuleType("custom_mod")
    m2.hidden = 1
    m2.__dir__ = lambda: ("z", "a", "m")
    assert m2.__dir__() == ("z", "a", "m")
    assert dir(m2) == ["a", "m", "z"]

    # Self-deleting module __dir__
    m_del = ModuleType("del_mod")
    m_del.kept = 1

    def self_del_dir():
        del m_del.__dict__["__dir__"]
        return ["once", "only"]

    m_del.__dir__ = self_del_dir
    assert dir(m_del) == ["once", "only"]
    assert "__dir__" not in m_del.__dict__
    assert "kept" in dir(m_del)

    # Non-callable __dir__ in module dict
    m3 = ModuleType("bad_dir_mod")
    m3.__dir__ = 123
    try:
        dir(m3)
        assert False, "expected TypeError"
    except TypeError:
        pass

    # Module subclass overriding __dir__
    class SubMod(ModuleType):
        def __dir__(self):
            return ["from_subclass", "a_first"]

    sm = SubMod("submod")
    sm.__dir__ = lambda: ["from_dict"]
    assert dir(sm) == ["a_first", "from_subclass"]
    assert ModuleType.__dir__(sm) == ["from_dict"]

    # Module subclass with custom __dict__
    class SubModDict(ModuleType):
        @property
        def __dict__(self):
            return {"b_key": 1, "a_key": 2}

    assert dir(SubModDict("smd")) == ["a_key", "b_key"]

    class SubModBadDict(ModuleType):
        @property
        def __dict__(self):
            return 123

    try:
        SubModBadDict("smbd").__dir__()
        assert False, "expected TypeError"
    except TypeError:
        pass

    # Uninitialized module
    m0 = ModuleType.__new__(ModuleType)
    assert m0.__dir__() == []
    assert dir(m0) == []

    # ModuleType.__dir__ rejects non-modules
    try:
        ModuleType.__dir__(123)
        assert False, "expected TypeError"
    except TypeError:
        pass


# ---- Custom __dir__ on class & non-list iterables & error cases ----


def test_custom_dir_and_errors():
    # List returned by __dir__ is NOT mutated in place
    backing = ["c", "a", "b"]

    class ListDir:
        def __dir__(self):
            return backing

    res = dir(ListDir())
    assert res == ["a", "b", "c"]
    assert backing == ["c", "a", "b"]
    assert res is not backing

    # Non-list iterables: tuple, set, generator (duplicates preserved)
    class TupleDir:
        def __dir__(self):
            return ("y", "x")

    assert dir(TupleDir()) == ["x", "y"]

    class SetDir:
        def __dir__(self):
            return {"m", "a", "z"}

    assert dir(SetDir()) == ["a", "m", "z"]

    class GenDir:
        def __dir__(self):
            yield "b"
            yield "a"
            yield "b"

    assert dir(GenDir()) == ["a", "b", "b"]

    # Instance __dir__ attribute is ignored by dir()
    class Plain:
        pass

    p = Plain()
    p.__dir__ = lambda: ["nope"]
    dp = dir(p)
    assert "nope" not in dp
    assert "__dir__" in dp

    # __dir__ = None on class
    class NoneDir:
        __dir__ = None

    try:
        dir(NoneDir())
        assert False, "expected TypeError"
    except TypeError:
        pass

    # __dir__ raising propagates
    class RaiseDir:
        def __dir__(self):
            raise RuntimeError("boom")

    try:
        dir(RaiseDir())
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert str(e) == "boom"

    # __dir__ returning non-iterable
    class NonIterDir:
        def __dir__(self):
            return 99

    try:
        dir(NonIterDir())
        assert False, "expected TypeError"
    except TypeError:
        pass

    # __dir__ returning unsortable items
    class UnsortableDir:
        def __dir__(self):
            return [1, "a"]

    try:
        dir(UnsortableDir())
        assert False, "expected TypeError"
    except TypeError:
        pass

    # GenericAlias still works with dir()
    ga_d = dir(list[int])
    assert ga_d == sorted(ga_d)
    assert "__origin__" in ga_d and "__args__" in ga_d and "append" in ga_d

    # Bad arguments to dir()
    try:
        dir(1, 2)
        assert False, "expected TypeError"
    except TypeError:
        pass

    try:
        dir(x=1)
        assert False, "expected TypeError"
    except TypeError:
        pass


test_func_and_closure()
test_class_body()
test_object_dir()
test_object_dir_custom_dict_and_class()
test_type_dir()
test_module_dir()
test_custom_dir_and_errors()
print("ALL DIR TESTS PASSED")
