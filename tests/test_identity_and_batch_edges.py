"""Edges that length- or type-only checks miss: brace escapes in formats
that return themselves, pickle batch boundaries, and exact type docs."""
import builtins
import collections
import pickle
import pickletools
import types


def show(label, f):
    try:
        r = repr(f())
    except Exception as e:
        r = f"{type(e).__name__}: {e}"
    print(label, "->", r)


print("-- formats without fields")
for fmt in ("", "a", "abc", "{{", "}}", "{{}}", "a{{", "a}}b", "{{a}}{{b}}"):
    show(repr(fmt), lambda: (fmt.format(), fmt.format_map({})))
for fmt, args in (("{}", ("ab",)), ("{{{}}}", ("ab",)), ("{}{}", ("", "ab")),
                  ("{0:{1}}", ("ab", 5)), ("{!r}", ("ab",)), ("{}x", ("ab",))):
    show(repr(fmt), lambda: fmt.format(*args))
for fmt, arg in (("%s", "ab"), ("%5s", "ab"), ("%05s", "ab"), ("%.0s", "ab"),
                 ("%.s", "ab"), ("%.1s", "ab"), ("%s%%", "ab"), ("%%", ()),
                 ("%99999999999999999999s", "ab"), ("%.99999999999999999999s", "ab"),
                 ("%0000000000003s", "ab"), ("%..1s", "ab"), ("%-5s", "ab")):
    show(repr(fmt), lambda: fmt % arg)


class ListSub(list):
    pass


class DictSub(dict):
    pass


def batches(obj, proto):
    """How many objects each batch opcode collects, one entry per opcode."""
    out, stack = [], []
    for op, _, _ in pickletools.genops(pickle.dumps(obj, proto)):
        if op.name == "MARK":
            stack.append(0)
        elif op.name in ("APPENDS", "SETITEMS", "ADDITEMS"):
            out.append((op.name, stack.pop()))
        elif op.name in ("APPEND", "SETITEM"):
            out.append(op.name)
        elif stack and op.name.startswith("BININT"):
            stack[-1] += 1
    return out if len(out) < 9 else (len(out), out[:2], out[-2:])


print("-- pickle batches")
MAKERS = (lambda n: list(range(n)), lambda n: {i: i for i in range(n)},
          lambda n: set(range(n)), lambda n: ListSub(range(n)),
          lambda n: DictSub((i, i) for i in range(n)),
          lambda n: collections.OrderedDict((i, i) for i in range(n)),
          lambda n: collections.deque(range(n)))
for make in MAKERS:
    for n in (0, 1, 2, 999, 1000, 1001, 1002, 2000, 2001):
        obj = make(n)
        print(type(obj).__name__, n, [batches(obj, p) for p in (1, 2, 4)])
        assert all(pickle.loads(pickle.dumps(obj, p)) == obj for p in range(6))

print("-- type docs")
for t in (types.CellType, types.TracebackType, property, classmethod,
          staticmethod, super, type, int, object, types.FunctionType,
          types.MethodType, types.ModuleType):
    # Later 3.12 releases hyphenate one word.
    doc = t.__doc__.replace("floating-point", "floating point")
    print(t.__name__, repr(t.__text_signature__), repr(doc))

print("-- read-only members")
slot = type("S", (), {"__slots__": ("a",)}).__dict__["a"]


class Plain:
    pass


for obj, name in ((slot, "__name__"), (slot, "__objclass__"),
                  (types.SimpleNamespace(), "__dict__"), (Plain, "__mro__")):
    show(f"set {name}", lambda: setattr(obj, name, 5))
    show(f"del {name}", lambda: delattr(obj, name))
print(Plain.__mro__, slot.__name__, slot.__objclass__.__name__)

exc = SystemExit(3)
exc.code = 5
print(exc.code)
del exc.code
print(exc.code)
imp = ImportError("m")
del imp.msg
print(imp.msg)


class NamespaceSub(types.SimpleNamespace):
    pass


print(NamespaceSub(a=1).__dict__, NamespaceSub().__dict__)

print("-- which built-in exceptions define __new__")
print([n for n, t in sorted(vars(builtins).items()) if isinstance(t, type)
       and issubclass(t, BaseException) and "__new__" not in vars(t)])
show("bytearray", lambda: bytearray(b"a").__reduce_ex__(2, 3))
show("bytearray kw", lambda: bytearray(b"a").__reduce_ex__(proto=2))
