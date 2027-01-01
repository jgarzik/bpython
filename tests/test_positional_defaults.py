"""Positional calls use the current defaults and own them through return."""
import sys


def f(a, b=2, c=3):
    return a, b, c


def call(arg):
    return f(arg)


print(call(1), f(1, 9), f(1, 8, 9))
f.__defaults__ = (10, 11, 12, 13)
print(f(), call(4), f(4, 5), f(4, c=7))
f.__defaults__ = (42,)
try:
    call(1)
except TypeError as exc:
    print(exc)


class C:
    def method(self, x, y=4, /):
        return x, y


obj = C()
bound = obj.method
print(obj.method(2), bound(3))
C.method.__defaults__ = (9,)
print(obj.method(4), bound(5))


def gen(value=[]):
    yield value


it = gen()
gen.__defaults__ = None
print(next(it))


def traced(x, value=[]):
    traced.__defaults__ = None
    value.append(x)
    return value


def trace(frame, event, arg):
    if event == "call" and frame.f_code is traced.__code__:
        print(frame.f_locals["value"])
    return trace


sys.settrace(trace)
try:
    print(traced(7))
finally:
    sys.settrace(None)
