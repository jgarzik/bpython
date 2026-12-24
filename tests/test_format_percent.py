# `str % args` without floats: every combination of flags, width and
# precision for each conversion, argument counting, mappings, `*`, and
# the text of every error.


def show(e):
    return type(e).__name__ + ": " + str(e)


def pct(tmpl, args):
    try:
        return repr(tmpl % args)
    except Exception as e:
        return show(e)


FLAGS = {0: "", 1: "-", 2: "+", 3: " ", 4: "#", 5: "0", 6: "-0", 7: "+0",
         8: " #", 9: "#0", 10: "-+ #0", 11: "+ ", 12: "-#", 13: "00",
         14: "--"}
WIDTH = {0: "", 1: "1", 2: "6", 3: "12"}
PREC = {0: "", 1: ".", 2: ".0", 3: ".1", 4: ".4", 5: ".9"}
INTS = {0: "d", 1: "i", 2: "u", 3: "o", 4: "x", 5: "X", 6: "ld", 7: "hx",
        8: "Lo"}
TEXTS = {0: "s", 1: "r", 2: "a", 3: "c", 4: "ls"}


def cross(kinds, value):
    count = 0
    f = 0
    while f < len(FLAGS):
        w = 0
        while w < len(WIDTH):
            p = 0
            while p < len(PREC):
                k = 0
                while k < len(kinds):
                    tmpl = "%" + FLAGS[f] + WIDTH[w] + PREC[p] + kinds[k]
                    print(repr(tmpl), pct("[" + tmpl + "]", value))
                    count += 1
                    k += 1
                p += 1
            w += 1
        f += 1
    return count


print("ints 0", cross(INTS, 0))
print("ints 42", cross(INTS, 42))
print("ints -1234", cross(INTS, -1234))
print("ints big", cross(INTS, 2 ** 70 + 5))
print("ints -big", cross(INTS, -(10 ** 25)))
print("ints True", cross(INTS, True))
print("texts str", cross(TEXTS, "h\xe9\u20ac"))
print("texts char", cross(TEXTS, "x"))
print("texts int", cross(TEXTS, 8364))
print("texts none", cross(TEXTS, None))


class Point:
    def __repr__(self):
        return "Point(\xe9)"

    def __str__(self):
        return "pt"


class Base:
    def __repr__(self):
        return "<" + type(self).__name__ + ">"


class Index(Base):
    def __index__(self):
        return 77


class IntOnly(Base):
    def __int__(self):
        return 55


class Both(Base):
    def __index__(self):
        return 11

    def __int__(self):
        return 22


class BadIndex(Base):
    def __index__(self):
        raise RuntimeError("index failed")


class BadInt(Base):
    def __int__(self):
        raise ValueError("int failed")


class WrongInt(Base):
    def __int__(self):
        return "nope"


class MyInt(int):
    def __str__(self):
        return "myint"

    def __repr__(self):
        return "MyInt!"


class MyStr(str):
    def __str__(self):
        return "mystr"


VALUES = {0: 5, 1: -5, 2: "s", 3: None, 4: True, 5: Point(), 6: Index(),
          7: IntOnly(), 8: Both(), 9: BadIndex(), 10: BadInt(), 11: MyInt(9),
          12: MyStr("sub"), 13: 2 ** 100, 14: "", 15: "ab", 16: "\xe9",
          17: 0x10FFFF, 18: 0x110000, 19: -1, 20: WrongInt(), 21: int,
          22: 65, 23: "\U0001f600", 24: 0}
CONVS = {0: "%d", 1: "%i", 2: "%u", 3: "%o", 4: "%x", 5: "%X", 6: "%s",
         7: "%r", 8: "%a", 9: "%c", 10: "%5d|", 11: "%-5d|", 12: "%05d",
         13: "%+d", 14: "% d", 15: "%#x", 16: "%#o", 17: "%#X", 18: "%.3d",
         19: "%8.3d|", 20: "%-8.3x|", 21: "%#8.3x|", 22: "%#08x", 23: "%#-8o|",
         24: "%+08d", 25: "% 08d", 26: "%+.5d", 27: "%5s|", 28: "%-5s|",
         29: "%.1s", 30: "%5.1s|", 31: "%05s", 32: "%+s", 33: "%#s",
         34: "%5r|", 35: "%.3r", 36: "%-9a|", 37: "%5c|", 38: "%-5c|",
         39: "%05c", 40: "%.0c", 41: "%+c", 42: "%#c", 43: "%ld", 44: "%lld",
         45: "%hd", 46: "%Ld", 47: "%hhd", 48: "%zd", 49: "%5.2ld",
         50: "%lx", 51: "%hc", 52: "%ls", 53: "%lr", 54: "%hi", 55: "%b",
         56: "%y",
         57: "%k", 58: "%Z", 59: "%", 60: "%5", 61: "%.", 62: "%.3",
         63: "%-", 64: "%l", 65: "%5.3l", 66: "%\xe9", 67: "%\u20ac",
         68: "%\x00", 69: "%\x1f", 70: "%\x7f", 71: "% ", 72: "%!",
         73: "%(", 74: "%)", 75: "%.d", 76: "%.s", 77: "%..d", 78: "%5.5.5d",
         79: "%5 d", 80: "%d5", 81: "%1$d", 82: "%'d", 83: "%I", 84: "%D",
         85: "%S", 86: "%R", 87: "%C", 88: "%n", 89: "%p", 90: "%j",
         91: "%q", 92: "%t", 93: "%v", 94: "%w", 95: "%_", 96: "%~",
         97: "%\U0001f600", 98: "%\n", 99: "%020d", 100: "%-20x|",
         101: "%#20X|", 102: "%+#020o", 103: "%.20d", 104: "%30.25d|",
         105: "%#.20x", 106: "% #o", 107: "%- 6d|", 108: "%-+6d|",
         109: "%0-6d|", 110: "%+ d", 111: "%++d", 112: "%##x", 113: "%0#x",
         114: "%#0x", 115: "%#.0x", 116: "%#.0o", 117: "%.0d", 118: "%#5.0x|",
         119: "%#2x", 120: "%#3x", 121: "%#4x", 122: "%#04x", 123: "%#05x",
         124: "%+#5x|", 125: "% #5X|", 126: "%+#05X", 127: "%-#5x|",
         128: "%+3d", 129: "%+03d", 130: "%+02d", 131: "% 2d", 132: "%1d",
         133: "%01d", 134: "%1s", 135: "%0s", 136: "%00d"}

i = 0
while i < len(VALUES):
    j = 0
    while j < len(CONVS):
        print(i, repr(CONVS[j]), pct(CONVS[j], VALUES[i]))
        j += 1
    i += 1

# Literal text, `%%` and several conversions in one template.
print(pct("", ()), pct("plain", ()), pct("100%%", ()), pct("%%%%", ()))
print(pct("%%s", ()), pct("%%%s", "x"), pct("a%sb%sc", ("1", "2")))
print(pct("caf\xe9 %s \u20ac %d \U0001f600 %r", ("\xe9", 3, "\u20ac")))
print(pct("%s%s%s%s%s", (1, "a", None, True, Point())))
print(pct("%d-%i-%u-%o-%x-%X-%c-%r-%s", (1, 2, 3, 8, 255, 255, 66, 7, 8)))
print(pct("%5%|%-5%|%05%|%.2%|%+%|%#%", ()))
print(pct("%%", 5), pct("%%", "x"), pct("%%", ()), pct("%%", {}))
print(pct("%%", None), pct("%% %s", "x"), pct("%s %%", "x"))

# How many arguments a template takes.
print(pct("%s", ()), pct("%s %s", (1,)), pct("%s", (1, 2)), pct("", (1,)))
print(pct("x", 5), pct("x", "s"), pct("x", None), pct("x", (None,)))
print(pct("x", {}), pct("x", {"a": 1}), pct("x", Point()), pct("x", 1))
print(pct("%s", (1,)), pct("%d", ((1, 2),)), pct("%d %s", ((1, 2), 3)))
print(pct("%s", 5), pct("%s", "s"), pct("%s %s", "ab"), pct("%s", {"a": 1}))
print(pct("%d", []), pct("%d", [1, 2]), pct("%s %s", {}))
print(pct("%d %d", 5), pct("%d", (5, 6)), pct("%c%c", "ab"))
print(pct("%d", b"ab"), pct("%c", b"a"), pct("%s %s", b"ab"))

# Mapping keys.
D = {"a": 1, "b": "two", "": "empty", "a b": "spaced", "(": "open",
     "x)y": "never", "(p)": "paren", "\xe9": "accent", "n": -42,
     "%": "pct", "k": Point(), 1: "int-key", "1": "str-key"}
KEYED = {0: "%(a)s", 1: "%(a)d %(b)s", 2: "%(a)s %(a)s %(a)s", 3: "%()s",
         4: "%(a b)s", 5: "%((p))s", 6: "%(\xe9)s", 7: "%(n)+06d",
         8: "%(n)-8x|", 9: "%(missing)s", 10: "%(a", 11: "%(a)", 12: "%(",
         13: "%(a)s %s", 14: "%s %(a)s", 15: "%(a)s %%", 16: "%(a)%",
         17: "%(%)s", 18: "%(k)r %(k)s %(k)a", 19: "%(1)s", 20: "%(a)*d",
         21: "%(a).*d", 22: "%(b)5.1s|", 23: "%(a)c", 24: "%(n)c",
         25: "%(a)y", 26: "%(a)s%(b", 27: "%((a)s", 28: "%(a))s",
         29: "%(()s", 30: "%(a)(b)s", 31: "%(A)s", 32: "%( a)s",
         33: "%(a)5", 34: "x%(b)sy%(a)dz", 35: "%(n)#o %(n)#X",
         36: "%s", 37: "%s %s", 38: "%d", 39: "plain", 40: "%%"}
i = 0
while i < len(KEYED):
    print("keyed", i, pct(KEYED[i], D))
    i += 1
print(pct("%(a)s", ()), pct("%(a)s", (1,)), pct("%(a)s", 5), pct("%(a)s", "s"))
print(pct("%(a)s", 1.5), pct("%(a)s", None), pct("%(a)s", ({"a": 1},)))
print(pct("%(0)s", "abc"), pct("%(0)s", (1, 2)), pct("%(a)s", {}))


class Lookup(Base):
    def __getitem__(self, key):
        if key == "bad":
            raise ValueError("bad key")
        return "<" + key + ">"


class Missing(dict):
    def __missing__(self, key):
        return "missing:" + key


print(pct("%(x)s %(yy)s", Lookup()), pct("%(bad)s", Lookup()))
print(pct("%s", Lookup()), pct("%s %s", Lookup()), pct("x", Lookup()))
print(pct("%(q)s %(a)s", Missing(a=1)), pct("%(a)s", Point()))

# `*` takes the width or precision from the arguments.
STAR = {0: "%*d|", 1: "%-*d|", 2: "%.*d|", 3: "%*.*d|", 4: "%0*d|",
        5: "%*s|", 6: "%.*s|", 7: "%*.*s|", 8: "%*c|", 9: "%#*x|",
        10: "%+*.*d|", 11: "%**d", 12: "%*", 13: "%.*", 14: "%*.*",
        15: "%*%", 16: "%*5d", 17: "%5*d"}
STAR_ARGS = {0: (6, 42), 1: (-6, 42), 2: (0, 42), 3: (6, 3, 42),
             4: (6, -3, 42), 5: (3, "abcdef"), 6: (-3, "abcdef"),
             7: (8, 2, "abcdef"), 8: ("6", 42), 9: (None, 42), 10: (6,),
             11: (), 12: (True, 42), 13: (6, 4), 14: (70000, 2, 42),
             15: (3, 2 ** 31, 42), 16: (2 ** 63, 42), 17: (-(2 ** 63), 42),
             18: (2 ** 62, 42), 19: (3, -(2 ** 31), 42), 20: (3, 2 ** 70, 42),
             21: (6, 42, 7), 22: (1.5, 42), 23: (Index(), 42)}
i = 0
while i < len(STAR):
    j = 0
    while j < len(STAR_ARGS):
        print("star", i, j, pct(STAR[i], STAR_ARGS[j]))
        j += 1
    i += 1

# Limits of width and precision.
print(pct("%9223372036854775807d", 1), pct("%9223372036854775808d", 1))
print(pct("%.2147483647s", "abc"), pct("%.2147483648d", 1))
print(pct("%.2147483645d", 1), pct("%.2147483644x", 1))
print(pct("%99999999999999999999d", 1), pct("%.99999999999999999999d", 1))
print(pct("%4611686018427387904s", "x"), pct("%-4611686018427387904s", "x"))
print(len(pct("%5000d", 1)), len(pct("%.5000d", 1)), len(pct("%#.5000x", 1)))
print(pct("%d", 10 ** 4400), len(pct("%x", 10 ** 4400)))

# Errors name the index of the bad character.
print(pct("abc%y", 1), pct("%d%y", (1, 2)), pct("\u20ac\u20ac%5.2y", 1))
print(pct("%s%", "x"), pct("%s%5", "x"), pct("%y", ()), pct("%y%y", (1,)))
print(pct("%\xff", 1), pct("%\u0100", 1), pct("%5.3\u20ac", 1))


# The right operand gets its chance first when it is a str subclass that
# overrides `__rmod__`, and at all when `%` cannot use it otherwise.
class Right(str):
    def __rmod__(self, other):
        return "rmod(" + other + ")"


class Other(Base):
    def __rmod__(self, other):
        return "other-rmod"


class Fmt(str):
    def __mod__(self, other):
        return "fmt-mod"


print("%s" % Right("x"), "plain" % Right("x"), "%d" % Right("x"))
print("%s" % Other(), pct("%d", Other()), pct("no", Other()))
print(Fmt("%s") % 1, "%s" % Fmt("y"), str.__mod__(Fmt("%s|"), 2))
print("%s".__mod__(3), "%s %s".__mod__((1, 2)), str.__mod__("%r", "q"))
print(type("%s" % MyStr("z")).__name__, type(MyStr("%s") % 1).__name__)
print(pct(5, "%s"), pct(None, "x"), "%s".__rmod__(3))

X = "%s and %s"
X %= ("a", "b")
print(X)

# A long template keeps every piece in order.
LONG = ""
i = 0
while i < 200:
    LONG += "%(a)" + str(i % 7) + "d|%(b)-" + str(i % 5) + "s|"
    i += 1
OUT = LONG % {"a": 7, "b": "xy"}
print(len(OUT), OUT)
