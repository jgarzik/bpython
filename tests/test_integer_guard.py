# A guard may return an argument, a constant, or continue into Python.
import sys


def clamp(n):
    if n < 0:
        return 0
    return n + 1


def bound(x):
    if x >= 10:
        return x
    return x * 2


def countdown(n):
    if n <= 0:
        return n
    return countdown(n - 1)


class Number(int):
    def __lt__(self, other):
        return True


print([clamp(n) for n in (-1, 0, 2**80, Number(4), 0.25)])
print([bound(n) for n in (1, 10, 11)])
print(countdown(50))
try:
    countdown(sys.getrecursionlimit() + 10)
except RecursionError:
    print("limit")


def trace(frame, event, arg):
    if frame.f_code is clamp.__code__:
        print(event)
    return trace


sys.settrace(trace)
clamp(-1)
clamp(2)
sys.settrace(None)


def offset(value):
    return value - 1


print([offset(n) for n in (-2**60, -2**63, 12, 4.5)])


def caller(n):
    if n > 0:
        return sys._getframe().f_code.co_name
    return 0


print(caller(2))


def flexible(n, *extra):
    if n <= 0:
        return n
    return extra


def required(n, *, flag):
    if n <= 0:
        return n
    return flag


def pair(n, m=4):
    if n <= 0:
        return n
    return n + m


for _ in range(50):
    assert pair(-1) == -1

print(flexible(1, 2, 3), pair(2))
for code in (required.__code__, flexible.__code__, clamp.__code__):
    pair.__code__ = code
    try:
        print(pair(-1))
    except TypeError:
        print("missing keyword")
