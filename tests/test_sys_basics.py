# The sys module's core attributes and functions.
import sys

print(sys.version_info[0], sys.version_info[1])
print(sys.maxsize, sys.maxunicode, sys.byteorder, sys.hexversion >= 0x030C0000)
print(type(sys.modules).__name__, "sys" in sys.modules,
      "builtins" in sys.modules, sys.modules["sys"] is sys)
print(type(sys.path).__name__, type(sys.argv).__name__, len(sys.argv))
print(sys.getrecursionlimit())
sys.setrecursionlimit(500)
print(sys.getrecursionlimit())
sys.setrecursionlimit(1000)
try:
    sys.setrecursionlimit(0)
except ValueError as e:
    print(e)

print(sys.exc_info())
try:
    raise KeyError("k")
except KeyError as e:
    info = sys.exc_info()
    print(info[0].__name__, info[1] is e, info[2] is e.__traceback__)
    print(sys.exception() is e)
print(sys.exception())


def where():
    return sys._getframe().f_code.co_name, sys._getframe(1).f_code.co_name

print(where())
try:
    sys._getframe(100)
except ValueError as e:
    print(e)

s = sys.intern("some text")
print(s, sys.intern("some text") is s)
try:
    sys.intern(5)
except TypeError as e:
    print(e)

print(sys.getdefaultencoding(), sys.getfilesystemencoding())
print(sys.stdout.write("written\n"))
print("to stdout", file=sys.stdout)
sys.stdout.flush()


class Collect:
    def __init__(self):
        self.parts = []

    def write(self, text):
        self.parts.append(text)

out = Collect()
print("a", 1, None, sep="-", end="!\n", file=out)
print(out.parts)
saved = sys.stdout
sys.stdout = out
print("captured")
sys.stdout = saved
print(out.parts[-2:])
sys.stdout = None
print("dropped")
sys.stdout = saved

import builtins
print(builtins.len is len)
try:
    import no_such_module_anywhere
except ModuleNotFoundError as e:
    print(type(e).__name__, e)
try:
    sys.exit(3)
except SystemExit as e:
    print("exit", e.code)
sys.exit(0)
