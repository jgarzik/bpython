"""A TokenizerIter that fails gives back its references."""
import sys

from _tokenize import TokenizerIter

ROUNDS = 100


def leaked(make_readline, encoding=None):
    readline = make_readline()
    before = sys.getrefcount(readline), sys.getrefcount(encoding)
    for _ in range(ROUNDS):
        kwargs = {} if encoding is None else {"encoding": encoding}
        try:
            list(TokenizerIter(readline, extra_tokens=True, **kwargs))
        except Exception as exc:
            failure = type(exc).__name__
        else:
            failure = None
    after = sys.getrefcount(readline), sys.getrefcount(encoding)
    grew = [b - a >= ROUNDS for a, b in zip(before, after)]
    print(failure, "leaks readline, encoding:", grew)


def raising():
    def readline():
        raise ZeroDivisionError("readline")
    return readline


def wrong_type():
    def readline():
        return 1
    return readline


def one_line(line):
    def make():
        lines = []

        def readline():
            if lines:
                lines.clear()
                raise StopIteration
            lines.append(line)
            return line
        return readline
    return make


ENCODING = "".join(["utf", "-8"])

leaked(raising)
leaked(raising, ENCODING)
leaked(wrong_type)
leaked(wrong_type, ENCODING)
leaked(one_line("x = 1\n"))
leaked(one_line(b"x = 1\n"), ENCODING)
leaked(one_line("x = (\n"))
