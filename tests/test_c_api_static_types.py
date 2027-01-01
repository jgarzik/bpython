"""Types that C code defines with a static `PyTypeObject`."""
import _xxsubinterpreters as interpreters
import ctypes
import gc
import glob
import sys
import threading
import weakref
from ctypes import (PYFUNCTYPE, Structure, c_char_p, c_int, c_ssize_t,
                    c_uint, c_ulong, c_void_p, py_object, pythonapi)
from importlib.machinery import ExtensionFileLoader
from importlib.util import module_from_spec, spec_from_loader

TYPE_FIELDS = """
    refs type size name basicsize itemsize dealloc vectorcall_offset getattr
    setattr as_async repr as_number as_sequence as_mapping hash call str
    getattro setattro as_buffer flags doc traverse clear richcompare
    weaklistoffset iter iternext methods members getset base dict descr_get
    descr_set dictoffset init alloc new free is_gc bases mro cache subclasses
    weaklist del version_tag finalize vectorcall watched""".split()
C_KINDS = {"name": c_char_p, "doc": c_char_p, "flags": c_ulong,
           "version_tag": c_uint}


class TypeObject(Structure):
    _fields_ = [(name, C_KINDS.get(name, c_void_p if name not in (
        "refs", "size", "basicsize", "itemsize", "weaklistoffset",
        "dictoffset") else c_ssize_t)) for name in TYPE_FIELDS]


class MethodDef(Structure):
    _fields_ = [("name", c_char_p), ("function", c_void_p),
                ("flags", c_int), ("doc", c_char_p)]


class MemberDef(Structure):
    _fields_ = [("name", c_char_p), ("kind", c_int), ("offset", c_ssize_t),
                ("flags", c_int), ("doc", c_char_p)]


class GetSetDef(Structure):
    _fields_ = [("name", c_char_p), ("get", c_void_p), ("set", c_void_p),
                ("doc", c_char_p), ("closure", c_void_p)]


HAVE_GC, BASETYPE = 1 << 14, 1 << 10
READY = 1 << 12
O = py_object
UNARY = PYFUNCTYPE(O, O)
BINARY = PYFUNCTYPE(O, O, O)
STATIC = PYFUNCTYPE(O, c_void_p, O)
COMPARE = PYFUNCTYPE(O, O, O, c_int)
SIZE = PYFUNCTYPE(c_ssize_t, O)
INIT = PYFUNCTYPE(c_int, O, O, c_void_p)
DEALLOC = FREE = PYFUNCTYPE(None, c_void_p)

ready = pythonapi.PyType_Ready
ready.argtypes, ready.restype = [c_void_p], c_int

kept = []


def keep(v):
    kept.append(v)
    return v


def function(name):
    return ctypes.cast(getattr(pythonapi, name), c_void_p).value


def address(callback):
    return ctypes.cast(keep(callback), c_void_p).value


def table(size, slots):
    """A method table with callbacks at these places."""
    all_slots = keep((c_void_p * size)())
    for at, callback in slots.items():
        all_slots[at] = address(callback)
    return ctypes.addressof(all_slots)


def defs(kind, *rows):
    return ctypes.addressof(keep((kind * (len(rows) + 1))(*rows)))


def static(name, **fields):
    struct = keep(TypeObject(refs=1, name=name))
    for field, value in fields.items():
        if isinstance(value, ctypes._CFuncPtr):
            value = address(value)
        setattr(struct, field, value)
    return struct


def make(struct):
    """The type object of a struct, made ready."""
    if ready(ctypes.addressof(struct)) != 0:
        raise AssertionError("no exception")
    return py_object.from_buffer(c_void_p(ctypes.addressof(struct))).value


def attempt(f, *args):
    try:
        return f(*args)
    except Exception as e:
        return f"{type(e).__name__}: {e}"


print("an empty type")
struct = static(b"some.module.Empty", basicsize=16)
Empty = make(struct)
print(Empty, type(Empty), Empty.__name__, Empty.__qualname__,
      Empty.__module__, Empty.__doc__)
print(Empty.__mro__, Empty.__bases__, sorted(vars(Empty)))
print(Empty.__basicsize__, Empty.__itemsize__, hex(Empty.__flags__))
print(id(Empty) == ctypes.addressof(struct),
      repr(Empty.__repr__).rpartition(" at ")[0])
print(attempt(Empty))
print(attempt(setattr, Empty, "x", 1))
print(attempt(type, "Sub", (Empty,), {}))
print(make(struct) is Empty, Empty in object.__subclasses__())

print("its struct")
print(struct.type == id(type), struct.base == id(object),
      struct.dict == id(gc.get_referents(Empty.__dict__)[0]),
      struct.bases == id(Empty.__bases__), struct.mro == id(Empty.__mro__))
print(struct.getattro == function("PyObject_GenericGetAttr"),
      struct.setattro == function("PyObject_GenericSetAttr"),
      struct.alloc == function("PyType_GenericAlloc"),
      struct.free == function("PyObject_Free"))
print(struct.repr == TypeObject.from_address(id(object)).repr,
      struct.hash == TypeObject.from_address(id(object)).hash,
      struct.new, struct.iter, struct.call, struct.as_number)
print(struct.flags & READY != 0, struct.name)

print("methods and fields")


class Counter(Structure):
    _fields_ = [("refs", c_ssize_t), ("type", c_void_p), ("count", c_int)]


def counter(v):
    return Counter.from_address(id(v))


def counter_init(v, args, keywords):
    counter(v).count = args[0]
    return 0


def counter_add(a, b):
    if type(a) is not type(b):
        return NotImplemented
    return type(a)(counter(a).count + counter(b).count)


def counter_compare(a, b, op):
    if op != 2:
        return NotImplemented
    return counter(a).count == counter(b).count


def counter_more(v, by):
    counter(v).count += by
    return v


ends = []


def counter_dealloc(at):
    v = Counter.from_address(at)
    ends.append(v.count)
    # A Python class with this base has another one.
    FREE(TypeObject.from_address(v.type).free)(at)


READ_ONLY, KIND_INT, ML_O, ML_STATIC = 1, 1, 8, 32
struct = static(
    b"Counter", basicsize=24, flags=BASETYPE,
    doc=b"Counter(start)\n--\n\nCounts.",
    new=function("PyType_GenericNew"), init=INIT(counter_init),
    dealloc=DEALLOC(counter_dealloc),
    repr=UNARY(lambda v: f"<{counter(v).count}>"),
    richcompare=COMPARE(counter_compare),
    as_number=table(36, {0: BINARY(counter_add),
                         16: UNARY(lambda v: counter(v).count)}),
    as_sequence=table(10, {0: SIZE(lambda v: counter(v).count)}),
    methods=defs(
        MethodDef,
        (b"more", address(BINARY(counter_more)), ML_O,
         b"more($self, by, /)\n--\n\nAdds."),
        (b"same", address(STATIC(lambda _, v: v)), ML_O | ML_STATIC, None)),
    members=defs(MemberDef, (b"count", KIND_INT, 16, 0, b"the number"),
                 (b"fixed", KIND_INT, 16, READ_ONLY, None)),
    getset=defs(GetSetDef,
                (b"twice", address(UNARY(lambda v: 2 * counter(v).count)),
                 None, b"two times", None)))
Counter_ = make(struct)
print(Counter_, Counter_.__module__, Counter_.__doc__,
      Counter_.__text_signature__)
print(sorted(vars(Counter_)))
print(Counter_.more, Counter_.more.__doc__, Counter_.more.__text_signature__)
one, two = Counter_(1), Counter_(2)
print(one, one + two, len(two), int(two), one.count, two.twice, one == two,
      one == Counter_(1))
one.count = 7
print(one, one.more(3) is one, one, Counter_.same(5))
print(attempt(setattr, one, "fixed", 1), attempt(setattr, one, "x", 1),
      attempt(hash, one), attempt(lambda: one + 1), sep="\n")
del ends[:]
del one, two
print(ends)

print("a class with it as a base")


class Sub(Counter_):
    def __init__(self, *args):
        super().__init__(args[0] + 1)
        self.name = "sub"


v = Sub(3)
v.me = weakref.ref(v)
print(v, v.name, v + v, v.me() is v, Sub.__basicsize__, Sub.__base__)
del ends[:], v
print(ends)

print("bases")
base = static(b"b.Base", basicsize=24, flags=BASETYPE,
              new=function("PyType_GenericNew"),
              str=UNARY(lambda v: "from Base"), doc=b"The base.")
struct = static(b"b.Derived", base=ctypes.addressof(base),
                repr=UNARY(lambda v: "from Derived"))
Derived = make(struct)
print(Derived.__mro__, base.flags & READY != 0, struct.basicsize,
      struct.new == base.new, struct.str == base.str)
print(str(Derived()), repr(Derived()), Derived.__doc__, Derived.__base__.__doc__)
print(sorted(vars(Derived)))
list_struct = TypeObject.from_address(id(list))
lengths = []
list_init = PYFUNCTYPE(c_int, O, O, c_void_p)(list_struct.init)


def items_init(v, args, keywords):
    lengths.append(len(args))
    return list_init(v, args, keywords)


struct = static(b"b.Items", base=id(list), flags=BASETYPE,
                basicsize=list.__basicsize__ + 8, init=INIT(items_init),
                members=defs(MemberDef,
                             (b"extra", KIND_INT, list.__basicsize__, 0,
                              None)))
Items = make(struct)
items = Items("abc")
items.extra = 5
items.append(items)
print(items[:3], len(items), items.extra, lengths, Items.__mro__)
print(struct.flags & HAVE_GC != 0, struct.traverse == list_struct.traverse,
      struct.iter == list_struct.iter,
      struct.as_sequence == list_struct.as_sequence,
      gc.is_tracked(items))
Tracked = type("Tracked", (Items,), {})
v = Tracked()
alive = weakref.ref(v)
v.append(v)
del v, items
gc.collect()
print(alive())
print(type("Three", (Items,), {"__slots__": ()})("xyz"))

print("what is wrong")
print(attempt(make, static(None, basicsize=16)))
print(attempt(make, static(b"b.Heap", base=id(Sub), basicsize=32)))
print(attempt(make, static(b"b.Untraced", basicsize=16, flags=HAVE_GC)))
print(attempt(make, static(b"b.Final", base=id(bool))))

repaired = static(None, basicsize=16)
print(attempt(make, repaired))
repaired.name = b"b.Repaired"
print(make(repaired), repaired.flags & READY != 0)

print("rules for the hash and for new")
equal = static(b"b.Equal", basicsize=16, new=function("PyType_GenericNew"),
               richcompare=COMPARE(lambda a, b, op: True))
Equal = make(equal)
print(Equal.__hash__, attempt(hash, Equal()),
      equal.hash == function("PyObject_HashNotImplemented"))
hashed = make(static(b"b.Hashed", basicsize=16, hash=SIZE(lambda v: 99),
                     new=function("PyType_GenericNew")))
print(hash(hashed()), hashed() == hashed(), "__new__" in vars(hashed))

print("a type that owns an object")


class Box(Structure):
    _fields_ = [("refs", c_ssize_t), ("type", c_void_p), ("item", c_void_p)]


pythonapi.Py_IncRef.argtypes = [py_object]
pythonapi.Py_DecRef.argtypes = [c_void_p]


def box_init(v, args, keywords):
    pythonapi.Py_IncRef(args[0])
    Box.from_address(id(v)).item = id(args[0])
    return 0


def box_dealloc(at):
    item, box = Box.from_address(at).item, Box.from_address(at)
    box.item = None
    if item:
        pythonapi.Py_DecRef(item)
    pythonapi.PyObject_Free(c_void_p(at))
    ends.append("box")


struct = static(b"b.Box", basicsize=24, flags=BASETYPE,
                new=function("PyType_GenericNew"), init=INIT(box_init),
                dealloc=DEALLOC(box_dealloc),
                members=defs(MemberDef, (b"item", 6, 16, READ_ONLY, None)))
BoxType = make(struct)
del ends[:]
v = BoxType(["in the box"])
print(v.item, ends)
del v
print(ends)

print("the module xxsubtype")
[file] = glob.glob("/usr/lib/python3.12/lib-dynload/xxsubtype.*.so")
loader = ExtensionFileLoader("xxsubtype", file)
xxsubtype = module_from_spec(spec_from_loader("xxsubtype", loader))
loader.exec_module(xxsubtype)
spamdict, spamlist = xxsubtype.spamdict, xxsubtype.spamlist

for tp in spamlist, spamdict:
    print(tp, tp.__mro__, tp.__basicsize__ - tp.__base__.__basicsize__,
          tp.__doc__, sorted(vars(tp)))
v = spamlist([1, 2])
v.append(v)
v.setstate(42)
print(v.getstate(), v.state, v[:2], v[2] is v, len(v), type(v + [3]))
print(attempt(v.setstate, "x"), attempt(v.getstate, 1), attempt(spamlist, 5),
      attempt(setattr, v, "state", 1), sep="\n")
print(spamlist.classmeth(1, k=2), v.classmeth(), v.staticmeth(1, k=2),
      spamlist.staticmeth())
d = spamdict({1: 2}, x=3)
d.setstate(-3)
print(d, d.state, d.getstate(), attempt(lambda: d["no"]), d == {1: 2, "x": 3})
print(type(d.copy()), attempt(hash, d))


class Both(spamlist):
    pass


b = Both("xy")
b.name, b.itself = "b", b
b.setstate(9)
alive = weakref.ref(b)
print(b, b.state, vars(b)["name"], Both.__mro__[1:3])
del b
gc.collect()
print(alive())
print(attempt(xxsubtype.bench, v, "state", 10) >= 0,
      attempt(xxsubtype.bench, v, "none"))

print("the module in other interpreters", flush=True)
USE = f"""
import gc
from importlib.machinery import ExtensionFileLoader
from importlib.util import module_from_spec, spec_from_loader
loader = ExtensionFileLoader("xxsubtype", {file!r})
xxsubtype = module_from_spec(spec_from_loader("xxsubtype", loader))
loader.exec_module(xxsubtype)
spamlist, spamdict = xxsubtype.spamlist, xxsubtype.spamdict
assert id(spamlist) == {id(spamlist)} and spamlist.__mro__[1] is list


class Both(spamlist):
    pass


for i in range(300):
    v, d = Both([i, str(i)]), spamdict(a=i)
    v.setstate(i)
    d.setstate(-i)
    v.append(v)
    assert v.state == i and d.state == -i and v[:2] == [i, str(i)], v
    assert spamlist.classmeth(i) == (spamlist, (i,), None)
    assert [1, 2] + spamlist([3]) == [1, 2, 3] and d == {{"a": i}}
gc.collect()
"""
for isolated in True, False:
    interpreter = interpreters.create(isolated=isolated)
    interpreters.run_string(interpreter, USE + "print('one', len(v), flush=True)")
    interpreters.destroy(interpreter)
print(spamlist([1]).getstate(), len(Both([1, 2])))
ends = []


def work():
    interpreter = interpreters.create()
    interpreters.run_string(interpreter, USE)
    interpreters.destroy(interpreter)
    ends.append("done")


# CPython 3.12 crashes if interpreters do this at the same time.
if sys.implementation.name == "bpython":
    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    exec(USE)
    for t in threads:
        t.join()
    assert ends == ["done"] * 4, ends
