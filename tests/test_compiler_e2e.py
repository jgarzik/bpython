import _ast
import collections
import enum
import functools
import sys

# 1. eval() and exec() basics, scopes, closures, and leading whitespace
assert eval("  \t 1 + 2 * 3") == 7
assert eval("x ** 2 + y", {"x": 5}, {"y": 4}) == 29

ns = {}
exec("a = 10\nb = a * 3\n", ns)
assert ns["a"] == 10 and ns["b"] == 30

# exec with closure
def make_cell_code():
    secret = 41
    def inner():
        return secret
    return inner.__code__, inner.__closure__

cc, clos = make_cell_code()
out = {}
exec(cc, out, out, closure=clos)

# 2. compile() modes: exec, eval, single, PyCF_ONLY_AST + round-trip
c_eval = compile("sum(i * i for i in range(6))", "<eval>", "eval")
assert eval(c_eval) == 55

tree = compile("x = [i + 1 for i in range(4)]", "<ast>", "exec",
               _ast.PyCF_ONLY_AST)
assert isinstance(tree, _ast.Module)
assert isinstance(tree.body[0], _ast.Assign)
c_from_ast = compile(tree, "<ast>", "exec")
ns2 = {}
exec(c_from_ast, ns2)
assert ns2["x"] == [1, 2, 3, 4]

# 3. PEP 701 nested f-strings and debug f"{x=}" compiled from source
src_fstr = '''
x = 42
s1 = f"{x=}"
s2 = f"outer {f"inner {x + 1}"}"
s3 = f"{'a' + 'b':>5}"
'''
ns3 = {}
exec(src_fstr, ns3)
assert ns3["s1"] == "x=42"
assert ns3["s2"] == "outer inner 43"
assert ns3["s3"] == "   ab"

# 4. PEP 709 inlined comprehensions + local isolation
ns4 = {}
exec('''
def f():
    i = "outer"
    res = [i * 2 for i in range(4)]
    return i, res
out = f()
''', ns4)
assert ns4["out"] == ("outer", [0, 2, 4, 6])

# 5. Match/case compiled from source
ns5 = {}
exec('''
def classify(v):
    match v:
        case {"kind": "pt", "x": x, "y": y, **rest}:
            return ("pt", x + y, rest)
        case [first, *mid, last]:
            return ("seq", first, mid, last)
        case int(n) if n > 0:
            return ("pos", n)
        case _:
            return ("other",)
res = [
    classify({"kind": "pt", "x": 3, "y": 4, "z": 9}),
    classify([1, 2, 3, 4]),
    classify(7),
    classify(-1),
]
''', ns5)
assert ns5["res"] == [
    ("pt", 7, {"z": 9}),
    ("seq", 1, [2, 3], 4),
    ("pos", 7),
    ("other",),
]

# 6. try/except* (ExceptionGroup) compiled from source
ns6 = {}
exec('''
caught = []
try:
    raise ExceptionGroup("eg", [ValueError("v1"), KeyError("k1")])
except* ValueError as e:
    caught.append(("V", len(e.exceptions)))
except* KeyError as e:
    caught.append(("K", len(e.exceptions)))
''', ns6)
assert ns6["caught"] == [("V", 1), ("K", 1)]

# 7. PEP 695 generic def and type alias compiled from source
ns7 = {}
exec('''
type Pair[T] = tuple[T, T]
def identity[T](x: T) -> T:
    return x
out = (Pair.__name__, len(Pair.__type_params__), identity(99))
''', ns7)
assert ns7["out"] == ("Pair", 1, 99)

# 8. Stdlib modules newly unblocked by _thread + source compiler
assert collections.Counter("mississippi")["s"] == 4
Pt = collections.namedtuple("Pt", ["x", "y"])
assert Pt(3, 4).x == 3 and Pt(3, 4).y == 4


class Color(enum.Enum):
    RED = 1
    BLUE = 2


assert Color.RED.name == "RED" and Color.BLUE.value == 2
assert functools.reduce(lambda a, b: a + b, [1, 2, 3, 4]) == 10
assert sys.float_info.max_10_exp == 308
assert sys.flags.optimize in (0, 1, 2)
print("compiler e2e ok")
