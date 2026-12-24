# Differential tests for the `_string` native module (`formatter_parser`,
# `formatter_field_name_split`, `formatteriterator`, `fieldnameiterator`).
import gc
import _string


def show_err(fn, *args, **kwargs):
    try:
        r = fn(*args, **kwargs)
        print("OK:", repr(r))
    except Exception as exc:
        print("ERR:", type(exc).__name__, str(exc))


def show_arity_err(fn, *args, **kwargs):
    try:
        r = fn(*args, **kwargs)
        print("OK:", repr(r))
    except Exception as exc:
        msg = str(exc)
        idx = msg.find("()")
        if idx >= 0:
            msg = msg[idx:]
        print("ARITY:", type(exc).__name__, msg)


# --- module surface ------------------------------------------------------
print("module:", _string.__name__, repr(_string.__doc__))
print("public:", sorted(n for n in _string.__dict__ if not n.startswith("__")))


# --- iterator type surface -----------------------------------------------
fp_it = _string.formatter_parser("a{0}b")
_, fn_it = _string.formatter_field_name_split("a.b[0]")

for label, it in (("formatter", fp_it), ("fieldname", fn_it)):
    tp = type(it)
    print(label, "type:", tp.__name__, tp.__qualname__, tp.__module__)
    print(label, "bases:", tp.__bases__, "mro:", tp.__mro__)
    print(label, "self iter:", iter(it) is it)
    print(label, "gc tracked:", gc.is_tracked(it))
    show_err(tp)

    def make_sub(base=tp):
        class Sub(base):
            pass
        return Sub

    show_err(make_sub)


# --- argument validation -------------------------------------------------
for name, fn in (
    ("formatter_parser", _string.formatter_parser),
    ("formatter_field_name_split", _string.formatter_field_name_split),
):
    print("args:", name)
    show_arity_err(fn)
    show_arity_err(fn, "a", "b")
    show_arity_err(fn, x="a")
    for bad in (None, 123, 1.5, b"abc", bytearray(b"abc"), ["a"]):
        show_err(fn, bad)


# --- formatter_parser: valid inputs --------------------------------------
parser_ok = [
    "",
    "abc",
    "h\u00e9llo \U0001f600",
    "a\x00b",
    "{{",
    "}}",
    "a{{b}}c",
    "{{}}",
    "{{{0}}}",
    "{{{{}}}}",
    "a{{{{b}}}}c",
    "{}",
    "{0}",
    "{foo}",
    "{0.a[1].b}",
    "a{0}b{1}c",
    "{0!r}",
    "{0!s}",
    "{0!a}",
    "{0!x}",
    "{0!:}",
    "{0!}}",
    "{0!\x00}",
    "{0!\u00e9}",
    "{0!\U0001f600}",
    "{0:}",
    "{0:10}",
    "{0!r:10}",
    "{0!r:}",
    "{0:>10.2f}",
    "{0:{1}}",
    "{0:{1:{2}}}",
    "{0:a{1}b{2}c}",
    "{0:{1!r:>5}}",
    "{a[b:c]}",
    "{a[b!c]}",
    "{a[b}c]}",
    "{a[{]}",
    "{a[0][1].x!r:5}",
    "{0:{1!r:{2}}}",
    "\u00e9{\u03b1!\U0001f600:\u20ac{0}}\U0001f30d",
    "\ud800{\ud801!\ud802:\ud803}\ud804",
]

for s in parser_ok:
    print("parse:", repr(s), "->", repr(list(_string.formatter_parser(s))))

# Exhausted iterator stays exhausted.
it = _string.formatter_parser("x")
print("exhaust:", next(it))
show_err(next, it)
show_err(next, it)


# --- formatter_parser: error cases ---------------------------------------
parser_err = [
    "{",
    "}",
    "a}b",
    "a{b",
    "{{{",
    "{{}",
    "}}}",
    "{a[b",
    "{a[b]",
    "{a{b}}",
    "{0!",
    "{0!}",
    "{0!r",
    "{0!rs}",
    "{0!r:10",
    "{0:10",
    "{0:{1}",
    "{0:{1:{2}}",
]

for s in parser_err:
    print("parse err:", repr(s), end=" -> ")
    show_err(lambda s=s: list(_string.formatter_parser(s)))


# --- formatter_parser: mid-iteration error and resumption ----------------
for s in ("ok{0}bad{", "a}b{0}c", "{0!rs}c", "{a{b}}c"):
    print("parse resume:", repr(s))
    it = _string.formatter_parser(s)
    for step in range(5):
        print(" ", step, end=" ")
        show_err(next, it)


# --- formatter_field_name_split: valid and partial-error inputs ----------
split_cases = [
    "",
    "0",
    "1",
    "01",
    "123",
    str(2**63 - 1),
    "\u0661\u0662",
    "\uff11\uff12",
    "-1",
    "+1",
    " 1",
    "1 ",
    "abc",
    "a1",
    "1a",
    "\u00b2",
    "h\u00e9llo",
    "\U0001f30d",
    ".a",
    "[0]",
    "[foo]",
    ".a[0].b",
    "0.a[1].b[foo][01][-1][.x][a.b][\u0661\u0662]",
    "a[0][1]",
    "a[\u00e9].\U0001f600[0]",
    "\ud800.\udfff[\ud801]",
    "0.a",
    "0[0]",
    "0.",
    "0[]",
    "[0].a",
    "a.",
    "a..",
    "a..b",
    "a[]",
    "a[0",
    "a[0]x",
    "a[0]x.c",
    "a[b].",
    "a[" + str(2**63 - 1) + "]",
    "a[" + str(2**63) + "]",
    "a[" + "9" * 30 + "a]",
]

for s in split_cases:
    first, rest = _string.formatter_field_name_split(s)
    items = []
    err = None
    try:
        for item in rest:
            items.append((type(item[0]).__name__, item[0],
                          type(item[1]).__name__, item[1]))
    except Exception as exc:
        err = (type(exc).__name__, str(exc))
    print("split:", repr(s), "->", type(first).__name__, repr(first),
          items, err)


# --- formatter_field_name_split: immediate overflow errors ---------------
for s in (str(2**63), "9" * 30, "9" * 30 + "a", "\u0669" * 30):
    print("split overflow:", repr(s), end=" -> ")
    show_err(_string.formatter_field_name_split, s)


# --- fieldnameiterator: mid-iteration error and resumption ---------------
for s in ("a[0]x.c", "a..b", "a[" + "9" * 30 + "].b", "a[0"):
    print("split resume:", repr(s))
    first, it = _string.formatter_field_name_split(s)
    print("  first:", repr(first))
    for step in range(5):
        print(" ", step, end=" ")
        show_err(next, it)


# --- str subclass inputs -------------------------------------------------
class MyStr(str):
    pass


ms = MyStr("lit{0.x!r:>4}end")
parsed = list(_string.formatter_parser(ms))
print("subclass parse:", parsed,
      [tuple(type(x).__name__ for x in t) for t in parsed])

first, rest = _string.formatter_field_name_split(MyStr("a.b[0][c]"))
rest_list = list(rest)
print("subclass split:", type(first).__name__, repr(first),
      [(type(a).__name__, a, type(b).__name__, b) for a, b in rest_list])

first_only, rest_only = _string.formatter_field_name_split(MyStr("whole"))
print("subclass whole:", type(first_only).__name__, repr(first_only),
      list(rest_only))


# --- Formatter-like end-to-end driver on top of _string ------------------
class MiniFormatter:
    def format(self, fmt, *args, **kwargs):
        out, _ = self._vformat(fmt, args, kwargs, 2, 0)
        return out

    def _vformat(self, fmt, args, kwargs, depth, auto):
        if depth < 0:
            raise ValueError("Max string recursion exceeded")
        parts = []
        for lit, field_name, spec, conv in _string.formatter_parser(fmt):
            if lit:
                parts.append(lit)
            if field_name is not None:
                if field_name == "":
                    if auto is False:
                        raise ValueError(
                            "cannot switch from manual field specification "
                            "to automatic field numbering"
                        )
                    field_name = str(auto)
                    auto += 1
                elif field_name.isdigit():
                    if auto:
                        raise ValueError(
                            "cannot switch from manual field specification "
                            "to automatic field numbering"
                        )
                    auto = False
                obj = self._get_field(field_name, args, kwargs)
                if conv == "s":
                    obj = str(obj)
                elif conv == "r":
                    obj = repr(obj)
                elif conv == "a":
                    obj = ascii(obj)
                elif conv is not None:
                    raise ValueError(f"Unknown conversion specifier {conv}")
                spec, auto = self._vformat(spec, args, kwargs, depth - 1, auto)
                parts.append(format(obj, spec))
        return "".join(parts), auto

    def _get_field(self, field_name, args, kwargs):
        first, rest = _string.formatter_field_name_split(field_name)
        obj = args[first] if isinstance(first, int) else kwargs[first]
        for is_attr, key in rest:
            obj = getattr(obj, key) if is_attr else obj[key]
        return obj


class Box:
    def __init__(self, items):
        self.items = items


mf = MiniFormatter()
print("mf basic:", mf.format("{0}-{k}-{0!r}-{1:>4}", "a", 7, k=2))
print("mf nested:", mf.format("{0:{1}}", 7, ">4"))
print("mf auto:", mf.format("{}:{}:{}", 1, 2, 3))
print("mf attr/item:", mf.format("{b.items[1]} + {0.items[k]!r}",
                                 Box({"k": "hi"}), b=Box([10, 20])))
print("mf escaped:", mf.format("{{{0}}}", "ok"))
show_err(mf.format, "{}{0}", 1, 2)
show_err(mf.format, "{0!z}", 1)


# --- repeated allocation / error stress check ----------------------------
for _ in range(200):
    list(_string.formatter_parser("a{{b}}{0.x[1]!r:>{w}}c"))
    first, rest = _string.formatter_field_name_split("0.a[1].b[c]")
    list(rest)
    try:
        list(_string.formatter_parser("bad{0!rs}"))
    except ValueError:
        pass
    try:
        _, r = _string.formatter_field_name_split("a[0]x")
        list(r)
    except ValueError:
        pass
print("stress: ok")
