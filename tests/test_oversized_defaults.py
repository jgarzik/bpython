"""Too many arguments with more defaults than positional parameters."""


def f(a, b, /, *, key=0):
    return a, b, key


f.__defaults__ = (1, 2, 3)
print(f())
try:
    f(1, 2, 3, key=4)
except TypeError as exc:
    print(exc)
