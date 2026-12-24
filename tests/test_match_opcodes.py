import _collections


def match_map(obj):
    match obj:
        case {"a": x, "b": y, **rest}:
            return ("ab", x, y, rest)
        case {"a": x}:
            return ("a", x)
        case {}:
            return ("empty",)
        case _:
            return ("other",)


assert match_map({"a": 1, "b": 2, "c": 3}) == ("ab", 1, 2, {"c": 3})
assert match_map({"a": 10}) == ("a", 10)
assert match_map({"z": 9}) == ("empty",)
assert match_map([1, 2]) == ("other",)

# defaultdict must NOT trigger __missing__ during mapping pattern match
dd = _collections.defaultdict(int, {"a": 5})
assert match_map(dd) == ("a", 5)
assert "b" not in dd

# Duplicate key in mapping pattern raises ValueError at runtime
class KeyHolder:
    K = "dup"


try:
    match {"dup": 1}:
        case {KeyHolder.K: a, "dup": b}:
            assert False
except ValueError as e:
    assert "duplicate key" in str(e)


class Point:
    __match_args__ = ("x", "y")

    def __init__(self, x, y, z=0):
        self.x = x
        self.y = y
        self.z = z


def match_pt(obj):
    match obj:
        case Point(0, 0):
            return "origin"
        case Point(x, y, z=z) if z != 0:
            return ("3d", x, y, z)
        case Point(x, y):
            return ("2d", x, y)
        case int(n):
            return ("int", n)
        case str(s):
            return ("str", s)
        case bytearray(b):
            return ("ba", bytes(b))
        case list([a, b]):
            return ("list2", a, b)
        case _:
            return "none"


assert match_pt(Point(0, 0)) == "origin"
assert match_pt(Point(1, 2, 3)) == ("3d", 1, 2, 3)
assert match_pt(Point(4, 5)) == ("2d", 4, 5)
assert match_pt(42) == ("int", 42)
assert match_pt("hi") == ("str", "hi")
assert match_pt(bytearray(b"ok")) == ("ba", b"ok")
assert match_pt([7, 8]) == ("list2", 7, 8)
assert match_pt((1,)) == "none"

# Error cases for MATCH_CLASS
try:
    not_a_cls = 123
    match 1:
        case not_a_cls():
            pass
    assert False
except TypeError as e:
    assert str(e) == "called match pattern must be a class"

try:
    match Point(1, 2):
        case Point(1, 2, 3):
            pass
    assert False
except TypeError as e:
    assert str(e) == "Point() accepts 2 positional sub-patterns (3 given)"

try:
    match Point(1, 2):
        case Point(a, x=b):
            pass
    assert False
except TypeError as e:
    assert "multiple sub-patterns for attribute 'x'" in str(e)


class BadArgs:
    __match_args__ = ["x"]


try:
    match BadArgs():
        case BadArgs(1):
            pass
    assert False
except TypeError as e:
    assert "must be a tuple" in str(e)


class BadElem:
    __match_args__ = (123,)


try:
    match BadElem():
        case BadElem(1):
            pass
    assert False
except TypeError as e:
    assert "__match_args__ elements must be strings" in str(e)

print("match opcodes ok")
