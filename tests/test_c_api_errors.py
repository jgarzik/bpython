"""The functions of the C API for errors and arguments, through ctypes."""
import builtins
from ctypes import (POINTER, Structure, c_char_p, c_int, c_ssize_t, c_void_p,
                    cast, py_object, pythonapi)


def api(name, result, *args):
    f = pythonapi[name]
    f.restype = result
    f.argtypes = args
    return f


def attempt(f, *args):
    try:
        print("  ->", f(*args))
    except BaseException as e:
        print("  ", type(e).__name__, e, repr(e.__context__))


o = py_object

print("variables")
for name in sorted(dir(builtins)):
    c = getattr(builtins, name)
    if isinstance(c, type) and issubclass(c, BaseException):
        try:
            found = o.in_dll(pythonapi, "PyExc_" + name).value
        except ValueError:
            print("no", name)
        else:
            if found is not c:
                print("wrong", name)

# ctypes raises what is set when a function returns.
set_string = api("PyErr_SetString", None, o, c_char_p)
set_object = api("PyErr_SetObject", None, o, o)
set_null = api("PyErr_SetObject", None, o, c_void_p)
set_none = api("PyErr_SetNone", None, o)

print("set")
attempt(set_string, ValueError, "t\u00e4xt".encode())
attempt(set_string, ValueError, b"\xff")
attempt(set_string, int, b"no class of errors")
attempt(set_object, KeyError, "k")
attempt(set_object, KeyError, ("k", "l"))
attempt(set_object, KeyError, None)
attempt(set_null, KeyError, None)
attempt(set_none, StopIteration)
attempt(set_object, OSError, (2, "gone"))
attempt(set_object, UnicodeDecodeError, "too few")
own = ValueError("own")
attempt(set_object, Exception, own)
attempt(set_object, 5, "x")
try:
    1 / 0
except ZeroDivisionError:
    attempt(set_string, ValueError, b"with context")

print("matches")
given = api("PyErr_GivenExceptionMatches", c_int, o, o)
for error, wanted in (
        (ValueError, ValueError), (ValueError, Exception),
        (Exception, ValueError), (ValueError(), ValueError),
        (KeyError, (ValueError, (OSError, LookupError))), (KeyError, ()),
        (int, int), (int, object), (5, 5), (ValueError, 5)):
    print(given(error, wanted), end=" ")
print()
print(api("PyErr_ExceptionMatches", c_int, o)(ValueError))
api("PyErr_Clear", None)()

print("truth and ints")


class Odd:
    def __bool__(self):
        raise OSError("neither")


is_true = api("PyObject_IsTrue", c_int, o)
print([is_true(v) for v in (0, 1, "", "a", None, [], [0], 0.0, 2**70)])
attempt(is_true, Odd())


class Index:
    def __index__(self):
        return 7


as_int = api("_PyLong_AsInt", c_int, o)
print(as_int(-2**31), as_int(2**31 - 1), as_int(True), as_int(Index()))
for v in 2**31, -2**31 - 1, 2**63, -2**200, 1.5, "1":
    attempt(as_int, v)

print("attributes")


class Thing:
    kind = "thing"

    def __getattr__(self, name):
        return "made up"


get = api("PyObject_GenericGetAttr", o, o, o)
put = api("PyObject_GenericSetAttr", c_int, o, o, o)
thing = Thing()
print(get(thing, "kind"), put(thing, "kind", 5), thing.kind)
attempt(get, thing, "other")
attempt(get, thing, 5)
attempt(put, 5, "real", 1)

print("comparison of text")
compare = api("PyUnicode_CompareWithASCIIString", c_int, o, c_char_p)
for a, b in (("abc", b"abc"), ("abc", b"abd"), ("abd", b"abc"), ("ab", b"abc"),
             ("abc", b"ab"), ("", b""), ("\xe4", b"\xe4"), ("\u20ac", b"z"),
             ("a\0b", b"a"), ("\U0001f600", b""), ("ab\u20ac", b"ab")):
    print(compare(a, b), end=" ")
print()

print("positional arguments")
check = api("_PyArg_CheckPositional", c_int, c_char_p, c_ssize_t, c_ssize_t,
            c_ssize_t)
print(check(b"f", 1, 1, 2), check(b"f", 0, 0, 0))
for args in ((b"f", 0, 1, 1), (b"f", 0, 1, 2), (b"f", 3, 1, 2), (b"f", 3, 1, 1),
             (b"f", 1, 0, 0), (None, 0, 2, 2), (None, 5, 2, 3)):
    attempt(check, *args)


class Parser(Structure):
    _fields_ = [("initialized", c_int), ("format", c_char_p),
                ("keywords", POINTER(c_char_p)), ("function", c_char_p),
                ("message", c_char_p), ("pos", c_int), ("min", c_int),
                ("max", c_int), ("names", c_void_p), ("next", c_void_p)]


unpack = api("_PyArg_UnpackKeywords", c_void_p, POINTER(o), c_ssize_t, o, o,
             POINTER(Parser), c_int, c_int, c_int, POINTER(c_void_p))
parsers = {}


def parse(names, least, most, least_names, args, given, function=b"f",
          as_dict=False):
    """Unpacks a call f(*args, **given) and shows what is where."""
    key = names, function
    if key not in parsers:
        table = (c_char_p * (len(names) + 1))(*[n.encode() for n in names])
        parsers[key] = Parser(keywords=table, function=function), table
    parser = parsers[key][0]
    values = [*args] if as_dict else [*args, *given.values()]
    stack = (o * max(len(values), 1))(*values)
    out = (c_void_p * 8)()
    keywords = dict(given) if as_dict else tuple(given)
    null = o()
    at = unpack(stack, len(args), keywords if given and as_dict else null,
                keywords if given and not as_dict else null, parser, least,
                most, least_names, out)
    known = {id(v): v for v in (*args, *given.values())}
    return [known.get(v) for v in cast(at, POINTER(c_void_p))[:len(names)]] \
        if given else at != cast(out, c_void_p).value


print("keyword arguments")
for as_dict in False, True:
    for call in (
            (("a", "b"), 1, 2, 0, ("x",), {}),
            (("a", "b"), 1, 2, 0, ("x",), {"b": "y"}),
            (("a", "b"), 1, 2, 0, (), {"b": "y", "a": "x"}),
            (("a", "b"), 1, 2, 0, (), {"b": "y"}),
            (("a", "b"), 2, 2, 0, ("x",), {}),
            (("a", "b"), 1, 2, 0, ("x", "y"), {"b": "z"}),
            (("a", "b"), 1, 2, 0, ("x",), {"a": "z"}),
            (("a", "b"), 1, 2, 0, ("x",), {"c": "z"}),
            (("a", "b"), 1, 2, 0, ("x", "y", "z"), {}),
            (("a", "b"), 0, 2, 0, (), {"a": "x", "b": "y", "c": "z"}),
            (("a", "b"), 1, 1, 0, ("x", "y"), {}),
            (("a", "b"), 0, 0, 0, ("x",), {}),
            (("a", "b"), 0, 0, 1, (), {}),
            (("a", "b"), 0, 0, 1, (), {"a": "x"}),
            (("", "", "c"), 1, 3, 0, ("x",), {"c": "z"}),
            (("", "", "c"), 1, 3, 0, (), {"c": "z"}),
            (("", "", "c"), 2, 3, 0, ("x",), {"c": "z"}),
            (("", "", "c"), 2, 2, 0, ("x",), {}),
            (("k\u00e4",), 0, 1, 0, (), {"k\u00e4": "x"}),
            (("k\u00e4",), 0, 1, 0, (), {"ka": "x"}),
            (("a",), 0, 1, 0, (), {5: "x"})):
        attempt(lambda: parse(*call, as_dict=as_dict))
        attempt(lambda: parse(*call, as_dict=as_dict, function=None))
