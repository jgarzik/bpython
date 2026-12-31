"""Objects whose type C code made: their C fields, their end, the methods that
C functions implement, and how these find their module."""
import _contextvars as module
import gc
import glob
import sys
import warnings
import weakref
from ctypes import (POINTER, PYFUNCTYPE, c_char_p, c_int, c_long,
                    c_ssize_t, c_void_p, cast, py_object, pythonapi)
from importlib.machinery import ExtensionFileLoader
from importlib.util import module_from_spec, spec_from_loader

from c_types import (BASETYPE, HAVE_GC, UNARY, GetSetDef, MemberDef, MethodDef,
                     address, api, attempt, from_bases, from_module, from_spec,
                     o, p, show, spec, table, text, value_at)

READONLY = 1
HEADER = 16


class Tail:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("  del", self.name)

    def __repr__(self):
        return f"Tail({self.name})"


print("members")
KINDS = (("short", 0), ("int", 1), ("long", 2), ("float", 3), ("double", 4),
         ("string", 5), ("object", 6), ("char", 7), ("byte", 8), ("ubyte", 9),
         ("ushort", 10), ("uint", 11), ("ulong", 12), ("inplace", 13),
         ("bool", 14), ("object_ex", 16), ("longlong", 17), ("ulonglong", 18),
         ("ssize", 19), ("none", 20))
members = [(name.encode(), kind, HEADER + 8 * i, 0, b"doc of " + name.encode())
           for i, (name, kind) in enumerate(KINDS)]
members.append((b"fixed", 1, HEADER + 8, READONLY, None))
Fields = from_spec(spec("mod.Fields", HEADER + 8 * len(KINDS),
                        tp_members=table(MemberDef, members)))
show(Fields)
f = Fields()
names = [name for name, _ in KINDS] + ["fixed"]
print(Fields.short.__doc__, Fields.fixed.__doc__)
for name in names:
    print(" ", name, end="")
    attempt(getattr, f, name)
raw = cast(id(f), POINTER(c_long))
print([raw[2 + i] for i in range(len(KINDS))] == [0] * len(KINDS))
for value in (1, -1, 2**7, 2**15, 2**31, 2**63, 2**64, -2**64, 1.5, "a", "long",
              None, []):
    print(value)
    for name in names:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                setattr(f, name, value)
            except Exception as e:
                print(" ", name, type(e).__name__, e)
            else:
                print(" ", name, getattr(f, name),
                      [str(c.message) for c in caught])
for name in names:
    print(" ", name, end="")
    attempt(delattr, f, name)
attempt(delattr, f, "object_ex")
raw[2 + 1] = 77
cast(id(f) + HEADER + 8 * 5, POINTER(c_char_p))[0] = b"from C"
print(f.int, f.fixed, f.string)

print("fields of subclasses")


class Wide(Fields):
    __slots__ = "extra", "more"


wide = Wide()
wide.extra, wide.more, wide.long = "e", "m", 5
print(wide.extra, wide.more, wide.long, wide.short)


class Open(Fields):
    pass


opened = Open()
opened.x, opened.int = 1, 2
print(opened.x, opened.int, vars(opened))
Deep = from_bases(spec("mod.Deep", Fields.__basicsize__ + 8,
                       tp_members=table(MemberDef, [
                           (b"last", 2, Fields.__basicsize__, 0, None)])),
                  Fields)
deep = Deep()
deep.last, deep.long = 8, 9
print(deep.last, deep.long, Deep.__basicsize__ - Fields.__basicsize__)
One = from_spec(spec("mod.One", HEADER + 8))
Two = from_spec(spec("mod.Two", HEADER + 8))
attempt(type, "Mixed", (One, Two), {})
attempt(setattr, One(), "__class__", Two)


class Swap(One):
    pass


class Swapped(One):
    pass


swap = Swap()
swap.__class__ = Swapped
print(type(swap))

print("objects in fields")
f.object = Tail("replaced")
f.object = Tail("deleted")
del f.object
print(f.object)
tail = Tail("kept")
count = sys.getrefcount(tail)
f.object = f.object_ex = tail
print(sys.getrefcount(tail) - count, f.object is tail)
del f.object, f.object_ex
print(sys.getrefcount(tail) - count)

print("the end")
untrack = api("PyObject_GC_UnTrack", None, p)
drop = api("Py_DecRef", None, p)
OBJECT = [(b"object", 6, HEADER, 0, None)]


def field(self):
    """Where the only field of the object at `self` is."""
    return cast(self + HEADER, POINTER(c_void_p))


def class_of(self):
    return cast(self, POINTER(c_void_p))[1]


def free(self):
    """Frees the object and its reference to its class."""
    cls = class_of(self)
    PYFUNCTYPE(None, p)(cast(cls, POINTER(c_void_p))[40])(self)     # tp_free
    drop(cls)


def clear_field(self):
    old, field(self)[0] = field(self)[0], None
    drop(old)
    return 0


@PYFUNCTYPE(None, p)
def free_simple(self):
    print("  dealloc", value_at(field(self)[0]))
    clear_field(self)
    free(self)


Simple = from_spec(spec("mod.Simple", HEADER + 8, tp_dealloc=free_simple,
                        tp_members=table(MemberDef, OBJECT)))
count = sys.getrefcount(Simple)
simple = Simple()
simple.object = Tail("in simple")
print(sys.getrefcount(Simple) - count)
del simple
print(sys.getrefcount(Simple) - count)


class Heir(Simple):
    def __del__(self):
        print("  __del__", self.x)


count = sys.getrefcount(Heir)
heir = Heir()
heir.x = Tail("in dict of heir")
heir.object = Tail("in heir")
seen = weakref.ref(heir, lambda r: print("  weakref", r()))
del heir
print(sys.getrefcount(Heir) - count)

print("the collector")
# This has to be a C function, since Python code would make objects while the
# collector looks at all of them. The one of `Example` visits the same field.
[path] = glob.glob("/usr/lib/python3.12/lib-dynload/_testmultiphase.*.so")
loader = ExtensionFileLoader("_testmultiphase", path)
example = module_from_spec(spec_from_loader("_testmultiphase", loader))
loader.exec_module(example)
traverse = cast(id(example.Example), POINTER(c_void_p))[23]     # tp_traverse


@PYFUNCTYPE(c_int, p)
def clear(self):
    print("  clear")
    return clear_field(self)


@PYFUNCTYPE(None, p)
def free_node(self):
    untrack(self)
    clear_field(self)
    free(self)


gc.collect()
gc.disable()
Node = from_spec(spec("mod.Node", HEADER + 8, BASETYPE | HAVE_GC,
                      tp_dealloc=free_node, tp_traverse=traverse,
                      tp_clear=clear, tp_members=table(MemberDef, OBJECT)))
node = Node()
print(gc.is_tracked(node), gc.get_referents(node))
node.object = [node, Tail("in cycle")]
print(gc.collect())
print(gc.get_referents(node) == [node.object])
print(node in gc.get_referrers(node.object))
del node
print(gc.collect() > 0)


class Leaf(Node):
    __slots__ = "other"


leaf = Leaf()
leaf.object, leaf.other = leaf, [leaf, Tail("in leaf")]
del leaf
print(gc.collect() > 0)
MANAGED_DICT = 1 << 4
Keeper = from_spec(spec(
    "mod.Keeper", 0, BASETYPE | HAVE_GC | MANAGED_DICT,
    tp_traverse=pythonapi._PyObject_VisitManagedDict,
    tp_clear=pythonapi._PyObject_ClearManagedDict))
keeper = Keeper()
keeper.itself, keeper.tail = keeper, Tail("in dict of keeper")
dict_of = api("PyObject_GenericGetDict", o, o, p)
print(gc.get_referents(keeper) == [dict_of(keeper, None)])
del keeper
print(gc.collect() > 0)
gone = weakref.ref(Node)
del Node, Leaf
gc.collect()
print(gone())
gc.enable()

print("finalizers")


@PYFUNCTYPE(None, p)
def finalize(self):
    print("  finalize", cast(self, py_object).value.object)


Final = from_spec(spec("mod.Final", HEADER + 8, tp_finalize=finalize,
                       tp_members=table(MemberDef, OBJECT)))
final = Final()
final.object = 5
del final
saved, lives = [], [1, 2]


@PYFUNCTYPE(None, o)
def rise(self):
    # Only the collector's types remember that this has run.
    if lives:
        saved.append((lives.pop(), self))


Phoenix = from_spec(spec("mod.Phoenix", tp_finalize=rise))
phoenix = Phoenix()
del phoenix
print([(n, type(v).__name__) for n, v in saved])
saved.clear()
print([(n, type(v).__name__) for n, v in saved])
saved.clear()
print(saved, sorted(vars(Phoenix)))

print("methods")
VARARGS, KEYWORDS, NOARGS, O, CLASS, STATIC, COEXIST, FASTCALL = (
    1 << i for i in range(8))
METHOD = 0x200


def items(stack, n):
    return [cast(stack[i], py_object).value for i in range(n)]


with_tuple = PYFUNCTYPE(o, o, o)(lambda self, args: ("varargs", args))
with_dict = PYFUNCTYPE(o, o, o, p)(
    lambda self, args, kw: ("keywords", args, value_at(kw)))
without = PYFUNCTYPE(o, o, p)(lambda self, nothing: ("noargs", nothing))
with_one = PYFUNCTYPE(o, o, o)(lambda self, arg: ("o", arg))
fast = PYFUNCTYPE(o, o, POINTER(c_void_p), c_ssize_t)(
    lambda self, stack, n: ("fast", items(stack, n)))


def fast_names(self, stack, n, names):
    names = value_at(names)
    return "fast names", items(stack, n + len(names)
                               if names != "absent" else n), names


with_names = PYFUNCTYPE(o, o, POINTER(c_void_p), c_ssize_t, p)(fast_names)
with_class = PYFUNCTYPE(o, o, o, POINTER(c_void_p), c_ssize_t, p)(
    lambda self, cls, stack, n, names: (
        cls.__name__, type(self).__name__, *fast_names(self, stack, n, names)))
receiver = PYFUNCTYPE(o, o, p)(lambda self, nothing: self)
no_receiver = PYFUNCTYPE(o, p, p)(lambda self, nothing: self)
METHODS = ((b"varargs", with_tuple, VARARGS, b"varargs($self, /)\n--\n\nDoc."),
           (b"keywords", with_dict, VARARGS | KEYWORDS, b"Only doc."),
           (b"noargs", without, NOARGS, None), (b"one", with_one, O, None),
           (b"fast", fast, FASTCALL, None),
           (b"names", with_names, FASTCALL | KEYWORDS, None),
           (b"method", with_class, METHOD | FASTCALL | KEYWORDS, None),
           (b"of_class", receiver, NOARGS | CLASS, None),
           (b"static", no_receiver, NOARGS | STATIC, None))
methods = table(MethodDef, [(name, address(f), flags, doc)
                            for name, f, flags, doc in METHODS])


@PYFUNCTYPE(o, o, p)
def get_it(self, closure):
    return type(self).__name__, closure


@PYFUNCTYPE(c_int, o, p, p)
def set_it(self, value, closure):
    print("  set", value_at(value), closure)
    return 0


getset = table(GetSetDef, [(b"it", address(get_it), address(set_it), b"Doc.",
                            7), (b"fixed", address(get_it), None, None, None)])
Able = from_spec(spec("mod.Able", tp_methods=methods, tp_getset=getset))
show(Able)


class Abler(Able):
    pass


print(Able.varargs.__doc__, Able.varargs.__text_signature__,
      Able.keywords.__doc__, Able.keywords.__text_signature__, Able.it.__doc__)
CALLS = ((), {}), ((1,), {}), ((1, 2), {}), ((), {"k": 1}), ((1,), {"k": 2})
for able in Able(), Abler():
    for name, *_ in METHODS:
        name = name.decode()
        bound = getattr(able, name)
        print(name, type(bound).__name__, bound.__qualname__)
        for args, kw in CALLS:
            # An empty dict after ** would arrive as a dict in some calls.
            if kw:
                attempt(bound, *args, **kw)
                attempt(getattr(Able, name), able, *args, **kw)
            else:
                attempt(lambda: bound(*args))
                attempt(lambda: getattr(Able, name)(able, *args))
    print(able.it, able.fixed)
    able.it = 5
    del able.it
    attempt(setattr, able, "fixed", 1)
attempt(Able.noargs)
attempt(Able.noargs, 5)
attempt(Able.__dict__["of_class"], 5)
both = table(MethodDef, [(b"m", address(receiver), NOARGS | CLASS | STATIC,
                          None)])
attempt(from_spec, spec("mod.Bad", tp_methods=both))
Shadow = from_spec(spec("mod.Shadow", tp_repr=UNARY(lambda self: "slot"),
                        tp_methods=table(MethodDef, [
                            (b"__repr__", address(receiver), NOARGS, None),
                            (b"__str__", address(receiver), NOARGS | COEXIST,
                             None)])))
print(repr(Shadow()), {k: v for k, v in vars(Shadow).items()})

print("modules")
module_of = api("PyType_GetModule", p, o)
state_of = api("PyType_GetModuleState", p, o)
module_by_def = api("PyType_GetModuleByDef", p, o, p)
count = sys.getrefcount(module)
Owned = from_module(module, spec("mod.Owned"), o())
print(sys.getrefcount(module) - count, module_of(Owned) == id(module))
attempt(state_of, Able)
attempt(module_of, Able)
attempt(module_of, int)


class Inside(Owned):
    pass


attempt(module_of, Inside)
for cls in Owned, Inside, Able, int:
    attempt(lambda: module_by_def(cls, 12345))
owned = weakref.ref(Owned)
del Owned, Inside, cls
gc.collect()
print(owned(), sys.getrefcount(module) - count)

print("refused")
attempt(from_spec, spec(None))
attempt(from_spec, spec("mod.Bad", slots=[(-1, 0)]))
attempt(from_spec, spec("mod.Bad", slots=[(82, 0)]))
attempt(from_spec, spec("mod.Bad", flags=HAVE_GC))
attempt(from_spec, spec("mod.Bad", HEADER, tp_members=table(
    MemberDef, [(b"m", 1, HEADER, 0, None)]), tp_base=id(bool)))
attempt(from_bases, spec("mod.Bad"), (int, str))
attempt(from_bases, spec("mod.Bad"), 5)
attempt(from_bases, spec("mod.Bad"), (5,))
attempt(from_bases, spec("mod.Bad"), (object, int))
attempt(from_spec, spec("mod.Bad", tp_doc=text("a"), slots=[(
    56, address(text("b")))]))
attempt(from_spec, spec("mod.Bad", tp_members=table(MemberDef, []), slots=[(
    72, table(MemberDef, []))]))
