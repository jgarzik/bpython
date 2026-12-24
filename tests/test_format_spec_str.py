# The format-spec mini-language applied to strs, `object.__format__`,
# user `__format__` methods and the rules of `format()` itself.


def fmt(v, spec):
    try:
        return repr(f"{v:{spec}}")
    except Exception as e:
        return type(e).__name__ + ": " + str(e)


def method(v, spec):
    try:
        return repr(v.__format__(spec))
    except Exception as e:
        return type(e).__name__ + ": " + str(e)


ALIGN = {0: "", 1: "<", 2: ">", 3: "^", 4: "=", 5: "*<", 6: "x>", 7: "0^",
         8: "\u20ac^", 9: "\U0001f600>", 10: "<<", 11: "\xe9=", 12: "{<",
         13: "}^", 14: "\x00>"}
FLAGS = {0: "", 1: "+", 2: "-", 3: " ", 4: "#", 5: "z", 6: "0", 7: "+0",
         8: "z#"}
WIDTH = {0: "", 1: "1", 2: "4", 3: "9", 4: "10"}
GROUP = {0: "", 1: ",", 2: "_"}
PREC = {0: "", 1: ".0", 2: ".2", 3: ".5", 4: ".", 5: ".30"}
TYPE = {0: "", 1: "s", 2: "d", 3: "r", 4: "S", 5: "\u20ac"}


def cross(v):
    count = 0
    a = 0
    while a < len(ALIGN):
        f = 0
        while f < len(FLAGS):
            w = 0
            while w < len(WIDTH):
                g = 0
                while g < len(GROUP):
                    p = 0
                    while p < len(PREC):
                        t = 0
                        while t < len(TYPE):
                            spec = (ALIGN[a] + FLAGS[f] + WIDTH[w] + GROUP[g]
                                    + PREC[p] + TYPE[t])
                            print(repr(spec), fmt(v, spec))
                            count += 1
                            t += 1
                        p += 1
                    g += 1
                w += 1
            f += 1
        a += 1
    return count


print("cross ascii", cross("abcde"))
print("cross wide", cross("h\xe9\u20ac\U0001f600"))

VALUES = {0: "", 1: "a", 2: "abc", 3: "hello world", 4: "\xe9t\xe9",
          5: "\u4e2d\u6587", 6: "\U0001f600\U0001f601", 7: "a\x00b",
          8: "tab\there", 9: "x" * 40}
SPECS = {
    0: "", 1: "s", 2: "5", 3: "<5", 4: ">5", 5: "^5", 6: "^6", 7: "=5",
    8: "05", 9: "0<5", 10: "0>5", 11: ".0", 12: ".1", 13: ".2", 14: ".3s",
    15: "5.1", 16: "<5.1", 17: ">5.1", 18: "^5.1", 19: "1.5", 20: "50",
    21: "^51", 22: "-<7", 23: "+>7", 24: " ^7", 25: "\u4e2d^8",
    26: "\U0001f600<8", 27: "\xff>8", 28: "8s", 29: "08s", 30: ">08s",
    31: ".s", 32: "5.", 33: "5.s", 34: "ss", 35: "s5", 36: "5s5",
    37: "\u0665", 38: "\u0661\u0660", 39: ".\u0662",
    40: "9223372036854775807", 41: "999999999999999999999",
    42: ".999999999999999999999",
    43: "5.99999999", 44: ",", 45: "_", 46: ",s", 47: "_s", 48: "5,",
    49: "+", 50: "-", 51: " ", 52: "#", 53: "z", 54: "+s", 55: "#s",
    56: "zs", 57: " s", 58: "=", 59: "=s", 60: "==5", 61: "<=5", 62: "=<5",
    63: "x", 64: "d", 65: "f", 66: "c", 67: "n", 68: "%", 69: "5x",
    70: "\x00", 71: "\x7f", 72: "\x80", 73: "\xff", 74: "\u0100",
    75: "\U0010ffff", 76: "5\x01", 77: "5\x7f", 78: "5 ", 79: "5~",
    80: "5!", 81: "!", 82: "~", 83: "5\x20", 84: "<", 85: ">", 86: "^",
    87: "a<", 88: "a^3", 89: "^^3", 90: "<>3", 91: ">>>3", 92: "3<",
    93: "0", 94: "00", 95: "007", 96: "0.3", 97: "-", 98: "--", 99: "#5",
}

i = 0
while i < len(VALUES):
    j = 0
    while j < len(SPECS):
        print(i, repr(SPECS[j]), fmt(VALUES[i], SPECS[j]))
        j += 1
    i += 1

print(method("abc", 5), method("abc", None), method("abc", b"5"))
print(str.__format__("abc", ">5"), "abc".__format__(""))
print(fmt("x", "9223372036854775806"), fmt("x", "4611686018427387904"))


# A str subclass formats as a str, and the empty spec returns a real str.
class Shout(str):
    def __str__(self):
        return "SHOUT"


print(fmt(Shout("abc"), ""), fmt(Shout("abc"), ">5"), fmt(Shout("abc"), "s"))
print(type(Shout("abc").__format__("")) is str)


# `object.__format__` accepts only the empty spec.
class Plain:
    def __str__(self):
        return "plain!"


class NoStr:
    pass


print(fmt(Plain(), ""), fmt(Plain(), "5"), fmt(Plain(), "s"))
print(method(Plain(), ""), method(Plain(), "x"), method(Plain(), 3))
print(method(Plain(), None))
print(fmt(None, ""), fmt(None, "5"), fmt(None, "s"))
print(fmt(NotImplemented, ""), fmt(Ellipsis, ">9"))
print(fmt((1, 2), "10"), fmt([1], "x"))
print(fmt({1: 2}, ""), fmt({1: 2}, "<9"), fmt(b"ab", "5"))
print(fmt(int, ""), fmt(int, "5"), fmt(len, "s"))
print(fmt(NoStr(), "5"))


# User `__format__` methods: the spec arrives verbatim, and the result
# must be a str.
class Echo:
    def __format__(self, spec):
        return "<" + spec + ">"


class Number:
    def __format__(self, spec):
        return 42


class Nothing:
    def __format__(self, spec):
        return None


class Angry:
    def __format__(self, spec):
        raise KeyError("angry " + spec)


class StrChild:
    def __format__(self, spec):
        return Shout("child")


class NoFormat:
    __format__ = None


class Deferred:
    def __format__(self, spec):
        return format_helper(self, spec)


def format_helper(obj, spec):
    return f"{'deferred':{spec}}"


print(fmt(Echo(), ""), fmt(Echo(), "abc"), fmt(Echo(), ">>10.5f!"))
print(fmt(Echo(), "\u20ac \x00"), fmt(Echo(), "{}"))
print(fmt(Number(), ""), fmt(Number(), "x"))
print(fmt(Nothing(), ""))
print(fmt(Angry(), "now"))
print(fmt(StrChild(), ""), type(StrChild().__format__("")).__name__)
print(fmt(NoFormat(), ""))
print(fmt(Deferred(), ""), fmt(Deferred(), "*^12"), fmt(Deferred(), "d"))


# f-strings: conversions run before the spec, and a nested field
# supplies part of the spec.
width = 8
value = "caf\xe9"
print(f"{value!r:>{width}}|{value!a:<{width}}|{value!s:^{width}}|")
print(f"{value:{'*'}^{width}}|{value:.{2}}|{3:{'0'}{width}}|")
print(f"{Echo()!s:>{width}.3}|{Echo():{width}}|{Echo()!r:.6}|")
print(f"{'a':5}{'b':>5}{'c':^5}{'d':x<5}|")
print(f"{True}|{True:}|{True:5}|{True!r:5}|{None!s:6}|")
print(f"{12:{'>'}{6}{'x'}}|{'z':{''}}|")
