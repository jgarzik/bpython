# Control flow, calls, classes, generators and exceptions, printing only
# text so the test needs no numeric formatting.

def pick(flag, a, b="default"):
    if flag:
        return a
    return b


class Greeter:
    kind = "greeter"

    def __init__(self, name):
        self.name = name

    def greet(self):
        return self.name


class Loud(Greeter):
    def greet(self):
        return super().greet()


def words():
    yield "one"
    yield "two"
    yield "three"


def outer(prefix):
    def inner(word):
        return prefix if word is None else word
    return inner


print(pick(True, "yes"))
print(pick(False, "yes"))
print(pick(False, "yes", b="keyword"))
print(Loud("hello").greet())
print(Loud.kind)
print("yes" if isinstance(Loud("x"), Greeter) else "no")
for w in words():
    print(w)
print(outer("fallback")(None))
print(outer("fallback")("given"))

try:
    Loud("x").missing
except AttributeError:
    print("AttributeError")

try:
    raise ValueError("bad value")
except ValueError as e:
    print("caught")
finally:
    print("finally")

try:
    try:
        raise KeyError("k")
    except KeyError:
        raise RuntimeError("second")
except RuntimeError as e:
    print("chained" if type(e.__context__) is KeyError else "lost")

i = 0
while True:
    i = i + 1
    if i == 3:
        break
print("done", "with", "loop", sep="-")
