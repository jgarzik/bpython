"""Small parallel assignments preserve order without a temporary tuple."""
import dis


def swap(a, b):
    a, b = b, a
    return a - b


def rotate(a, b, c):
    a, b, c = c, a, b
    return a * 100 + b * 10 + c


def repeated(a, b):
    a, a = a, b
    return a


def choose(a, b, cond):
    x, y = (a, b) if cond else (b, a)
    return x - y


for f in (swap, rotate, repeated):
    print(f.__name__, any(i.opname == "BUILD_TUPLE"
                          for i in dis.get_instructions(f)))

print(swap(1, 2), rotate(1, 2, 3), repeated(1, 2))
print(choose(1, 2, True), choose(1, 2, False))


class Recorder:
    def __setattr__(self, key, value):
        print(key, value)


def assign(obj, a, b):
    obj.x, obj.y = b, a
    try:
        a, b, obj.z = a, b
    except ValueError as err:
        print(err)


assign(Recorder(), 1, 2)
