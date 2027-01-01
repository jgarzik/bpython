"""Exercise numeric dispatch through the exported CPython ABI."""
from ctypes import c_int, c_long, c_ssize_t, py_object, pythonapi


def api(name, result, *args):
    f = pythonapi["Py" + name]
    f.restype = result
    f.argtypes = args
    return f


def number(name, *args):
    op = api("Number_" + name, py_object, *([py_object] * len(args)))
    try:
        print(name, op(*args))
    except Exception as exc:
        print(name, type(exc).__name__, exc)


class Index:
    def __index__(self):
        return 13

    def __rand__(self, other):
        return "reflected", other


for name in ("And", "Or", "Xor", "Add", "Subtract", "Multiply", "Divmod",
             "TrueDivide", "FloorDivide", "Remainder", "Lshift", "Rshift"):
    number(name, -17, 3)
number("And", 7, Index())
number("Add", [1], [2])
number("Multiply", "ab", 3)
number("Remainder", 1, 0)
number("TrueDivide", 1, "x")
number("Power", 2, 200, 17)
number("Power", 3, 10, None)
for name in ("Absolute", "Negative", "Positive", "Invert"):
    number(name, -(1 << 80))
for name in ("Long", "Float", "Index"):
    for arg in (Index(), "19", 1.25):
        number(name, arg)
for value in (Index(), 1, False, 1.25, 1j, "13", object()):
    print(api("Index_Check", c_int, py_object)(value),
          api("Number_Check", c_int, py_object)(value))
for n in (1, -1, 0):
    print(api("Bool_FromLong", py_object, c_long)(n) is bool(n))
size = api("Number_AsSsize_t", c_ssize_t, py_object, py_object)
for value in (Index(), 1 << 90):
    try:
        print(size(value, IndexError))
    except IndexError as exc:
        print(exc)
