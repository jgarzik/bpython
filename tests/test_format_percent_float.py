# `str % args` with the float conversions: every combination of flags,
# width and precision for a few values, then a wider set of values.


import sys


def pct(tmpl, args):
    try:
        return repr(tmpl % args)
    except Exception as e:
        return type(e).__name__ + ": " + str(e)


FLAGS = {0: "", 1: "-", 2: "+", 3: " ", 4: "#", 5: "0", 6: "-0", 7: "+0",
         8: " #", 9: "#0", 10: "-+ #0", 11: "+ "}
WIDTH = {0: "", 1: "1", 2: "9", 3: "16"}
PREC = {0: "", 1: ".", 2: ".0", 3: ".1", 4: ".3", 5: ".10"}
KINDS = {0: "e", 1: "E", 2: "f", 3: "F", 4: "g", 5: "G", 6: "lf", 7: "s",
         8: "r", 9: "d", 10: "x", 11: "c"}


def cross(value):
    count = 0
    f = 0
    while f < len(FLAGS):
        w = 0
        while w < len(WIDTH):
            p = 0
            while p < len(PREC):
                k = 0
                while k < len(KINDS):
                    tmpl = "%" + FLAGS[f] + WIDTH[w] + PREC[p] + KINDS[k]
                    print(repr(tmpl), pct("[" + tmpl + "]", value))
                    count += 1
                    k += 1
                p += 1
            w += 1
        f += 1
    return count


print("cross 1234.5678", cross(1234.5678))
print("cross -0.000123", cross(-0.000123))
print("cross 0.0", cross(0.0))
print("cross -0.0", cross(-0.0))
print("cross inf", cross(1e999))
print("cross -inf", cross(-1e999))
print("cross nan", cross(1e999 - 1e999))
print("cross 1e25", cross(1e25))

VALUES = {
    0: 0.0, 1: -0.0, 2: 1.0, 3: -1.0, 4: 1.5, 5: 2.5, 6: 0.5, 7: 0.1,
    8: 0.30000000000000004, 9: 1e-7, 10: 1e-5, 11: 1e-4, 12: 9.9999e-5,
    13: 99999.95, 14: 999999.5, 15: 1e15, 16: 1e16, 17: 1e22, 18: 1e23,
    19: 123456789.123456789, 20: 3.141592653589793, 21: 1e100, 22: 1e-100,
    23: 5e-324, 24: 1.7976931348623157e308, 25: 1e999, 26: -1e999,
    27: 1e999 - 1e999, 28: 9007199254740993.0, 29: 0.125, 30: 8.5,
    31: 0.995, 32: 1.005, 33: 4.35, 34: 1 / 3, 35: 2 / 3, 36: 100.0,
}
CONVS = {
    0: "%e", 1: "%E", 2: "%f", 3: "%F", 4: "%g", 5: "%G", 6: "%.0e",
    7: "%.0f", 8: "%.0g", 9: "%#.0e", 10: "%#.0f", 11: "%#.0g", 12: "%.1e",
    13: "%.1f", 14: "%.1g", 15: "%.2f", 16: "%.3g", 17: "%.12e", 18: "%.12f",
    19: "%.12g", 20: "%.17g", 21: "%.20f", 22: "%.25e", 23: "%.40g",
    24: "%#g", 25: "%#.3g", 26: "%#.12g", 27: "%+e", 28: "%+f", 29: "%+g",
    30: "% e", 31: "% f", 32: "% g", 33: "%12e|", 34: "%12f|", 35: "%12g|",
    36: "%-14e|", 37: "%-14f|", 38: "%-14g|", 39: "%014e", 40: "%014f",
    41: "%014g", 42: "%+014.3e", 43: "%+014.3f", 44: "%+014.3g",
    45: "% 014.2f", 46: "%-014.2f|", 47: "%- 14.2f|", 48: "%-+14.2f|",
    49: "%#014.0f", 50: "%#14.0e|", 51: "%030.20f", 52: "%30.20g|",
    53: "%.100f", 54: "%.60e", 55: "%.330f", 56: "%5.1f", 57: "%05.1f",
    58: "%1.0f", 59: "%2.0f", 60: "%s", 61: "%r", 62: "%a", 63: "%10s|",
    64: "%.3s", 65: "%d", 66: "%i", 67: "%5d|", 68: "%x", 69: "%o",
    70: "%c", 71: "%lf", 72: "%Lg", 73: "%he", 74: "%.f", 75: "%.e",
    76: "%.g", 77: "%8.f|", 78: "%-8.g|", 79: "%+.e",
}

i = 0
while i < len(VALUES):
    j = 0
    while j < len(CONVS):
        print(i, repr(CONVS[j]), pct(CONVS[j], VALUES[i]))
        j += 1
    i += 1

print(pct("%*.*f|%-*.*e|%0*.*g", (10, 2, 3.14159, 14, 3, 31415.9, 9, 4, 0.5)))
print(pct("%.*f", (-3, 2.5)), pct("%.*g", (0, 2.5)), pct("%*f", (-12, 2.5)))
print(pct("%(a)08.3f %(b)+e %(a)g", {"a": 2.5, "b": -1e-9}))
print(pct("%.2147483648f", 1.5))

# CPython gh-158446. Older references can attempt a huge allocation.
if sys.implementation.name != "cpython" or sys.version_info >= (3, 12, 15):
    limit = (1 << 31) - 1 - 1024
    assert format(1.5, f".{limit}g") == "1.5"
    for precision in (limit + 1, limit + 1024):
        for code in "efg":
            spec = f".{precision}{code}"
            for value in (1.5, float("inf"), float("nan")):
                assert pct("%" + spec, value) == "ValueError: precision too big"
                assert pct(("%" + spec).encode(), value) == (
                    "ValueError: precision too big"
                )
                for number in (value, complex(value)):
                    try:
                        format(number, spec)
                    except ValueError as exc:
                        assert str(exc) == "precision too big"
                    else:
                        raise AssertionError(spec)
print(pct("%f", "1.5"), pct("%e", None), pct("%g", (1.5, 2.5)))
print(pct("%f %f", 1.5), pct("%f", ()), pct("%g", "x"))

# Ints and objects with `__float__` under the float conversions.


class Half:
    def __float__(self):
        return 0.5


class Bad:
    def __float__(self):
        return "half"


class Index:
    def __index__(self):
        return 3


print(pct("%f %e %g", (1, 2, 3)), pct("%.2f", True), pct("%g", 10 ** 30))
print(pct("%f", 2 ** 1024), pct("%.1f", -(2 ** 70)), pct("%e", 0))
print(pct("%.3f", Half()), pct("%f", Bad()), pct("%.1f", Index()))
print(pct("%d %x %o", (Half(), 255, 8)), pct("%d", 2.9), pct("%d", -2.9))
print(pct("%d", 1e999), pct("%d", 1e999 - 1e999), pct("%i", 1e20))
print(pct("%5.2d|", 7.9), pct("%c", 65.0), pct("%x", 255.0), pct("%u", 3.99))
