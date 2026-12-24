import math

INF = float("inf")
NINF = float("-inf")
NAN = float("nan")
DBL_MAX = 1.7976931348623157e+308
DBL_MIN = 2.2250738585072014e-308
SUBNORMAL = 5e-324


def show(label, fn, *args, **kwargs):
    try:
        r = fn(*args, **kwargs)
        print(f"{label}: OK {type(r).__name__} {r!r}")
    except Exception as e:
        print(f"{label}: ERR {type(e).__name__}: {e}")


def show_close(label, fn, x, tol=1e-12):
    try:
        r = fn(x)
        ok = math.isfinite(r)
        print(f"{label}: OK {type(r).__name__} finite={ok} r={r:.12g}")
    except Exception as e:
        print(f"{label}: ERR {type(e).__name__}: {e}")


# ---- module dir & constants ----
names = sorted(n for n in math.__dict__ if not n.startswith("__"))
print("names:", len(names), names)
print("pi:", repr(math.pi))
print("e:", repr(math.e))
print("tau:", repr(math.tau))
print("inf:", repr(math.inf), math.inf == INF)
print("nan:", repr(math.nan), math.isnan(math.nan), math.copysign(1.0, math.nan))


# ---- custom hook classes ----
class MyInt(int):
    pass


class MyFloat(float):
    pass


class Idx:
    def __init__(self, v):
        self.v = v

    def __index__(self):
        return self.v

    def __repr__(self):
        return f"Idx({self.v!r})"


class OnlyFloat:
    def __init__(self, v):
        self.v = v

    def __float__(self):
        return self.v

    def __repr__(self):
        return f"OnlyFloat({self.v!r})"


class CustomHooks:
    def __floor__(self):
        return "custom_floor"

    def __ceil__(self):
        return "custom_ceil"

    def __trunc__(self):
        return "custom_trunc"

    def __repr__(self):
        return "CustomHooks()"


class FloatSubHooks(float):
    def __floor__(self):
        return "sub_floor"

    def __ceil__(self):
        return "sub_ceil"

    def __trunc__(self):
        return "sub_trunc"


# ---- rounding: ceil, floor, trunc ----
for fn_name in ("ceil", "floor", "trunc"):
    fn = getattr(math, fn_name)
    for x in (
        0.0, -0.0, 0.5, -0.5, 1.2, -1.2, 2.0, -2.0,
        1e20, -1e20, 1e100, -1e100,
        0, 1, -1, True, False, 10**40, -10**40,
        MyInt(7), MyFloat(3.7), Idx(5), OnlyFloat(3.7),
        CustomHooks(), FloatSubHooks(2.7),
        INF, NINF, NAN, "abc", 1j,
    ):
        show(f"{fn_name}({x!r})", fn, x)


# ---- classification: isnan, isinf, isfinite ----
for fn_name in ("isnan", "isinf", "isfinite"):
    fn = getattr(math, fn_name)
    for x in (
        0.0, -0.0, 1.5, -1.5, SUBNORMAL, DBL_MIN, DBL_MAX,
        INF, NINF, NAN, -NAN, 0, 42, True, Idx(3), OnlyFloat(INF),
        10**400, "abc", 1j,
    ):
        show(f"{fn_name}({x!r})", fn, x)


# ---- isclose ----
show("isclose eq", math.isclose, 1.0, 1.0)
show("isclose kw ab", math.isclose, a=1.0, b=1.0)
show("isclose rel true", math.isclose, 1.0, 1.0 + 1e-10)
show("isclose rel false", math.isclose, 1.0, 1.0 + 1e-8)
show("isclose rel custom", math.isclose, 1.0, 1.05, rel_tol=0.1)
show("isclose abs", math.isclose, 0.0, 1e-12, abs_tol=1e-10)
show("isclose abs zero", math.isclose, 0.0, 1e-12)
show("isclose inf inf", math.isclose, INF, INF)
show("isclose ninf ninf", math.isclose, NINF, NINF)
show("isclose inf ninf", math.isclose, INF, NINF)
show("isclose inf fin", math.isclose, INF, 1e308)
show("isclose nan nan", math.isclose, NAN, NAN)
show("isclose nan 1", math.isclose, NAN, 1.0)
show("isclose nan rel_tol eq", math.isclose, 1.0, 1.0, rel_tol=NAN)
show("isclose nan rel_tol neq", math.isclose, 1.0, 2.0, rel_tol=NAN)
show("isclose neg rel_tol", math.isclose, 1.0, 1.0, rel_tol=-1e-9)
show("isclose neg abs_tol", math.isclose, 1.0, 1.0, abs_tol=-1e-9)
show("isclose missing", math.isclose, 1.0)
show("isclose too many pos", math.isclose, 1.0, 2.0, 3.0)
show("isclose bad kw", math.isclose, 1.0, 2.0, foo=3.0)


# ---- power, exp, log ----
for x in (0.0, -0.0, 1.0, 4.0, 2.25, SUBNORMAL, DBL_MAX, INF, NINF, -1.0, NAN, 1j):
    show(f"sqrt({x!r})", math.sqrt, x)

for x in (0.0, -0.0, 1.0, -1.0, 8.0, -27.0, 1e-300, -1e-300, SUBNORMAL, INF, NINF, NAN):
    if x in (-27.0, SUBNORMAL):
        show_close(f"cbrt({x!r})", math.cbrt, x)
    else:
        show(f"cbrt({x!r})", math.cbrt, x)

for x in (0.0, -0.0, 1.0, -1.0, -1000.0, 709.0, 710.0, INF, NINF, NAN):
    if x in (1.0, 709.0):
        show_close(f"exp({x!r})", math.exp, x)
    else:
        show(f"exp({x!r})", math.exp, x)

for x in (0.0, -0.0, 1.0, 10.0, -10.0, -1074.0, -1075.0, 1023.0, 1024.0, INF, NINF, NAN):
    show(f"exp2({x!r})", math.exp2, x)

for x in (0.0, -0.0, 1e-16, -1e-16, 1.0, -1.0, -100.0, 710.0, INF, NINF, NAN):
    show_close(f"expm1({x!r})", math.expm1, x) if abs(x) == 1.0 else show(f"expm1({x!r})", math.expm1, x)

for x in (1.0, math.e, 10.0, 100.0, 0.5, 0.0, -0.0, -1.0, INF, NINF, NAN, 10**400, 2**10000, -10**400):
    show_close(f"log({x!r})", math.log, x) if isinstance(x, int) and x > 100 else show(f"log({x!r})", math.log, x)

show("log(8, 2)", math.log, 8, 2)
show("log(1000, 10)", math.log, 1000, 10)
show("log(10**400, 10)", lambda: f"{math.log(10**400, 10):.12g}")
show("log(10, 1)", math.log, 10, 1)
show("log(10, 0)", math.log, 10, 0)
show("log(10, -2)", math.log, 10, -2)
show("log(nan, 1)", math.log, NAN, 1)
show("log(inf, inf)", math.log, INF, INF)
show("log()", math.log)
show("log(1, 2, 3)", math.log, 1, 2, 3)
show("log(1, base=2)", math.log, 1, base=2)

for x in (1, 2, 8, 1024, 0.25, 2**-1074, 2**1023, 2**10000, 0, -1, INF, NINF, NAN):
    show(f"log2({x!r})", math.log2, x)

for x in (1, 10, 1000, 10**22, 10**400, 0.01, 0, -1, INF, NINF, NAN):
    show(f"log10({x!r})", math.log10, x)

for x in (0.0, -0.0, 1e-16, -1e-16, 1.0, -0.5, -1.0, -2.0, INF, NINF, NAN):
    show_close(f"log1p({x!r})", math.log1p, x) if x in (1.0, -0.5) else show(f"log1p({x!r})", math.log1p, x)

for x, y in (
    (2.0, 3.0), (2.0, 0.0), (0.0, 0.0), (-0.0, 0.0), (NAN, 0.0), (1.0, NAN),
    (NAN, 1.0), (2.0, NAN), (1.0, INF), (1.0, NINF), (-1.0, INF), (-1.0, NINF),
    (2.0, INF), (2.0, NINF), (0.5, INF), (0.5, NINF),
    (INF, 2.0), (INF, -2.0), (NINF, 3.0), (NINF, 2.0), (NINF, -3.0), (NINF, -2.0),
    (0.0, 3.0), (-0.0, 3.0), (-0.0, 2.0), (0.0, -1.0), (-0.0, -2.0),
    (-2.0, 3.0), (-2.0, 2.0), (-2.0, 0.5), (1e200, 2.0), (1e-200, 2.0),
):
    show(f"pow({x!r}, {y!r})", math.pow, x, y)


# ---- trig and hyperbolic ----
for fn_name in ("sin", "cos", "tan"):
    fn = getattr(math, fn_name)
    for x in (0.0, -0.0, INF, NINF, NAN):
        show(f"{fn_name}({x!r})", fn, x)
    for x in (0.5, -0.5, 1.0, math.pi / 4, 1e10):
        show_close(f"{fn_name}({x!r})", fn, x)

for fn_name in ("asin", "acos", "atan"):
    fn = getattr(math, fn_name)
    for x in (0.0, -0.0, 1.0, -1.0, 1.5, -1.5, INF, NINF, NAN):
        show(f"{fn_name}({x!r})", fn, x)
    for x in (0.25, -0.25, 0.75, -0.75):
        show_close(f"{fn_name}({x!r})", fn, x)

for y, x in (
    (0.0, 0.0), (0.0, -0.0), (-0.0, 0.0), (-0.0, -0.0),
    (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0),
    (INF, INF), (INF, NINF), (NINF, INF), (NINF, NINF),
    (INF, 1.0), (NINF, 1.0), (1.0, INF), (-1.0, INF),
    (1.0, NINF), (-1.0, NINF), (NAN, 1.0), (1.0, NAN),
    (1.0, 1.0), (-1.0, 1.0),
):
    show(f"atan2({y!r}, {x!r})", math.atan2, y, x)

for fn_name in ("sinh", "cosh", "tanh"):
    fn = getattr(math, fn_name)
    for x in (0.0, -0.0, 711.0, -711.0, INF, NINF, NAN):
        show(f"{fn_name}({x!r})", fn, x)
    for x in (0.5, -0.5, 2.0, -2.0, 25.0):
        show_close(f"{fn_name}({x!r})", fn, x)

for x in (0.0, -0.0, 1e-10, -1e-10, 1.0, -1.0, 10.0, 1e20, 1e308, -1e308, INF, NINF, NAN):
    if x in (0.0, -0.0, INF, NINF, NAN):
        show(f"asinh({x!r})", math.asinh, x)
    else:
        show_close(f"asinh({x!r})", math.asinh, x)

for x in (1.0, 1.0 + 1e-10, 1.5, 2.0, 10.0, 1e20, 1e308, 0.5, 0.0, -1.0, INF, NINF, NAN):
    if x in (1.0, 0.5, 0.0, -1.0, INF, NINF, NAN):
        show(f"acosh({x!r})", math.acosh, x)
    else:
        show_close(f"acosh({x!r})", math.acosh, x)

for x in (0.0, -0.0, 1e-10, -1e-10, 0.25, -0.25, 0.75, -0.75, 1.0, -1.0, 2.0, -2.0, INF, NINF, NAN):
    if x in (0.0, -0.0, 1.0, -1.0, 2.0, -2.0, INF, NINF, NAN):
        show(f"atanh({x!r})", math.atanh, x)
    else:
        show_close(f"atanh({x!r})", math.atanh, x)

for x in (0.0, -0.0, math.pi, -math.pi / 2, INF, NINF, NAN):
    show(f"degrees({x!r})", math.degrees, x)
for x in (0.0, -0.0, 180.0, -90.0, INF, NINF, NAN):
    show(f"radians({x!r})", math.radians, x)


# ---- hypot and dist ----
show("hypot()", math.hypot)
show("hypot(-3)", math.hypot, -3)
show("hypot(-0.0, -0.0)", math.hypot, -0.0, -0.0)
show("hypot(3, 4)", math.hypot, 3, 4)
show("hypot(1, 2, 2)", math.hypot, 1, 2, 2)
show("hypot(1e300, 1e300)", math.hypot, 1e300, 1e300)
show("hypot(DBL_MAX, DBL_MAX)", math.hypot, DBL_MAX, DBL_MAX)
show("hypot(SUB, SUB)", math.hypot, SUBNORMAL, SUBNORMAL)
show("hypot(3e-320, 4e-320)", math.hypot, 3e-320, 4e-320)
show("hypot(inf, nan)", math.hypot, INF, NAN)
show("hypot(nan, ninf)", math.hypot, NAN, NINF)
show("hypot(1, nan)", math.hypot, 1.0, NAN)
show("hypot kw", math.hypot, x=1)

show("dist empty", math.dist, [], [])
show("dist 2d", math.dist, (1, 2), (4, 6))
show("dist gen", math.dist, (x for x in (0, 0, 0)), [1, 2, 2])
show("dist mismatch", math.dist, [1, 2], [3])
show("dist mismatch bad elem", math.dist, ["a"], ["b", "c"])
show("dist bad elem", math.dist, ["a"], ["b"])
show("dist inf nan", math.dist, [INF], [NAN])
show("dist inf0 0nan", math.dist, [INF, 0.0], [0.0, NAN])
show("dist max", math.dist, [DBL_MAX], [-DBL_MAX])


# ---- fabs, copysign, fmod, remainder, modf, frexp, ldexp ----
for x in (0.0, -0.0, -3.5, 3.5, INF, NINF, NAN):
    show(f"fabs({x!r})", math.fabs, x)

for x, y in (
    (1.0, -1.0), (-1.0, 1.0), (0.0, -0.0), (-0.0, 0.0),
    (1.0, -0.0), (INF, -1.0), (NAN, -1.0), (1.0, -NAN),
):
    show(f"copysign({x!r}, {y!r})", math.copysign, x, y)

for x, y in (
    (5.5, 2.0), (-5.5, 2.0), (5.5, -2.0), (-5.5, -2.0),
    (0.0, 1.0), (-0.0, 1.0), (-0.0, -1.0), (4.0, 2.0), (-4.0, 2.0),
    (1.0, INF), (-1.0, NINF), (1.0, 0.0), (INF, 1.0), (INF, INF),
    (NAN, 1.0), (1.0, NAN), (NAN, 0.0), (INF, NAN),
):
    show(f"fmod({x!r}, {y!r})", math.fmod, x, y)

for x, y in (
    (5.0, 2.0), (3.0, 2.0), (-3.0, 2.0), (-5.0, 2.0), (4.0, 2.0),
    (0.0, 1.0), (-0.0, 1.0), (1.0, INF), (-0.0, INF),
    (1.0, 0.0), (INF, 1.0), (INF, INF), (NAN, 0.0), (1.0, NAN),
    (SUBNORMAL * 3, SUBNORMAL * 2),
):
    show(f"remainder({x!r}, {y!r})", math.remainder, x, y)

for x in (0.0, -0.0, 3.5, -3.5, 3.0, -3.0, 1e20, INF, NINF, NAN):
    show(f"modf({x!r})", math.modf, x)

for x in (0.0, -0.0, 1.0, -1.0, 0.5, 8.0, SUBNORMAL, DBL_MIN, DBL_MAX, INF, NINF, NAN):
    show(f"frexp({x!r})", math.frexp, x)

for x, i in (
    (0.5, 1), (0.5, 1024), (0.5, 1025), (1.0, -1074), (1.0, -1075),
    (1.0 + 2**-52, -1075), (-1.0, -2000), (0.0, 10**100), (-0.0, 10**100),
    (INF, -10**100), (NINF, 10**100), (NAN, 10), (1.0, 10**100),
    (1.0, -10**100), (1.0, True), (1.0, 1.5), (1.0, Idx(2)),
):
    show(f"ldexp({x!r}, {i!r})", math.ldexp, x, i)


# ---- nextafter and ulp ----
for x, y in (
    (0.0, 1.0), (0.0, -1.0), (-0.0, 1.0), (0.0, -0.0), (-0.0, 0.0),
    (0.0, 0.0), (-0.0, -0.0), (SUBNORMAL, -1.0), (-SUBNORMAL, 1.0),
    (1.0, 2.0), (1.0, 0.0), (DBL_MAX, INF), (INF, 0.0),
    (NAN, 1.0), (1.0, NAN),
):
    show(f"nextafter({x!r}, {y!r})", math.nextafter, x, y)

show("nextafter steps=0", math.nextafter, 0.0, -0.0, steps=0)
show("nextafter steps=0 nan", math.nextafter, 1.0, NAN, steps=0)
show("nextafter steps=1 sub", math.nextafter, SUBNORMAL, -1.0, steps=1)
show("nextafter steps=2 sub", math.nextafter, SUBNORMAL, -1.0, steps=2)
show("nextafter steps=2 -sub", math.nextafter, -SUBNORMAL, 1.0, steps=2)
show("nextafter steps=10", math.nextafter, 1.0, 2.0, steps=10)
show("nextafter steps=huge", math.nextafter, 1.0, 2.0, steps=10**100)
show("nextafter steps=Idx", math.nextafter, 1.0, 2.0, steps=Idx(3))
show("nextafter steps=None", math.nextafter, 1.0, 2.0, steps=None)
show("nextafter steps=-1", math.nextafter, 1.0, 2.0, steps=-1)
show("nextafter pos3", math.nextafter, 1.0, 2.0, 3)
show("nextafter badkw", math.nextafter, 1.0, 2.0, foo=1)

for x in (0.0, -0.0, SUBNORMAL, DBL_MIN, 1.0, -1.0, 2.0, DBL_MAX, -DBL_MAX, INF, NINF, NAN):
    show(f"ulp({x!r})", math.ulp, x)


# ---- fsum, sumprod, prod ----
show("fsum empty", math.fsum, [])
show("fsum [-0.0]", math.fsum, [-0.0])
show("fsum 0.1*10", math.fsum, [0.1] * 10)
show("fsum cancel", math.fsum, [1e100, 1.0, -1e100, 1e-100, 1e50, -1.0, -1e50])
show("fsum half-even", math.fsum, [1e-16, 1.0, 1e16])
show("fsum inf", math.fsum, [1.0, INF])
show("fsum ninf", math.fsum, [1.0, NINF])
show("fsum inf+ninf", math.fsum, [INF, NINF])
show("fsum nan", math.fsum, [1.0, NAN])
show("fsum overflow", math.fsum, [1e308, 1e308])
show("fsum noniter", math.fsum, 42)
show("fsum bad elem", math.fsum, [1, "a"])

show("sumprod empty", math.sumprod, [], [])
show("sumprod ints", math.sumprod, [1, 2, 3], [4, 5, 6])
show("sumprod bigints", math.sumprod, [10**30, 2], [10**30, 3])
show("sumprod floats", math.sumprod, [1e100, 1.0, -1e100], [1.0, 1.0, 1.0])
show("sumprod mixed", math.sumprod, [1, 2.5, True], [3.0, 4, 2.0])
show("sumprod -0.0", math.sumprod, [-0.0], [1.0])
show("sumprod inf", math.sumprod, [1e308, 1e308], [2.0, -2.0])
show("sumprod mismatch", math.sumprod, [1, 2], [3])
show("sumprod nonnum", math.sumprod, ["a", "b"], [2, 3])

show("prod empty", math.prod, [])
show("prod empty start", math.prod, [], start=5)
show("prod ints", math.prod, [2, 3, 4])
show("prod bigints", math.prod, [10**15, 10**15, 10**15])
show("prod floats", math.prod, [1.5, 2.0, 3])
show("prod mixed", math.prod, [2, 3, 4.5, 2])
show("prod str", math.prod, ["a"], start=3)
show("prod pos2", math.prod, [1, 2], 3)
show("prod badkw", math.prod, [1, 2], foo=3)


# ---- integer & combinatorics ----
for n in (0, 1, 2, 5, 12, 20, 21, 50, 100, True, False, Idx(6), -1, -10**100, 10**100, 1.0, "a"):
    show(f"factorial({n!r})", math.factorial, n)

show("gcd()", math.gcd)
show("gcd(0)", math.gcd, 0)
show("gcd(-12)", math.gcd, -12)
show("gcd(True)", math.gcd, True)
show("gcd(MyInt(-5))", math.gcd, MyInt(-5))
show("gcd(48, 18)", math.gcd, 48, 18)
show("gcd(48, 18, 30)", math.gcd, 48, 18, 30)
show("gcd big", math.gcd, 123456789 * 10**50, 987654321 * 10**50)
show("gcd early1 bad", math.gcd, 1, "x")
show("gcd kw", math.gcd, a=1)

show("lcm()", math.lcm)
show("lcm(0)", math.lcm, 0)
show("lcm(-12)", math.lcm, -12)
show("lcm(True)", math.lcm, True)
show("lcm(MyInt(-5))", math.lcm, MyInt(-5))
show("lcm(4, 6)", math.lcm, 4, 6)
show("lcm(4, 6, 15)", math.lcm, 4, 6, 15)
show("lcm(0, 5)", math.lcm, 0, 5)
show("lcm big", math.lcm, 12 * 10**40, 18 * 10**40)
show("lcm early0 bad", math.lcm, 0, "x")
show("lcm kw", math.lcm, a=1)

for n in (
    0, 1, 2, 3, 4, 15, 16, 17, 2**32 - 1, 2**32, 2**64 - 1, 2**64,
    2**64 + 1, 10**50 - 1, 10**50, 10**50 + 1, 10**100,
    True, MyInt(9), Idx(25), -1, -10**40, 4.0,
):
    show(f"isqrt({n!r})", math.isqrt, n)

for n, k in (
    (0, 0), (5, 0), (5, 1), (5, 2), (5, 5), (5, 6),
    (10, 3), (67, 33), (127, 15), (100, 50), (200, 100),
    (10**30, 0), (10**30, 1), (10**30, 3), (10**30, 10**30 - 2),
    (10**30, 10**30 + 1), (MyInt(5), MyInt(1)),
    (-1, 2), (2, -1), (10**100, 10**99), (5.0, 2),
):
    show(f"comb({n!r}, {k!r})", math.comb, n, k)

show("perm(5)", math.perm, 5)
show("perm(5, None)", math.perm, 5, None)
for n, k in (
    (0, 0), (5, 0), (5, 1), (5, 2), (5, 5), (5, 6),
    (20, 20), (100, 10), (10**30, 0), (10**30, 1), (10**30, 3),
    (MyInt(5), MyInt(1)), (-1, 2), (2, -1), (10**100, 10**99),
):
    show(f"perm({n!r}, {k!r})", math.perm, n, k)


# ---- special functions: gamma, lgamma, erf, erfc ----
for x in (
    1.0, 2.0, 5.0, 10.0, 23.0, 0.5, -0.5, -1.5, -2.5,
    100.0, 171.0, 172.0, -170.5, -200.5, 1e-25, 1e-320,
    0.0, -0.0, -1.0, -2.0, INF, NINF, NAN,
):
    if x in (0.5, -0.5, -1.5, -2.5, 100.0, 171.0, 1e-25):
        show_close(f"gamma({x!r})", math.gamma, x)
    else:
        show(f"gamma({x!r})", math.gamma, x)

for x in (
    1.0, 2.0, 5.0, 10.0, 0.5, -0.5, -1.5, 100.0, 1e10, 1e-25, 1e308,
    0.0, -0.0, -1.0, -2.0, INF, NINF, NAN,
):
    if x in (5.0, 10.0, 0.5, -0.5, -1.5, 100.0, 1e10, 1e-25):
        show_close(f"lgamma({x!r})", math.lgamma, x)
    else:
        show(f"lgamma({x!r})", math.lgamma, x)

for x in (0.0, -0.0, 0.5, -0.5, 1.0, -1.0, 2.0, 6.0, -6.0, INF, NINF, NAN):
    if x in (0.5, -0.5, 1.0, -1.0, 2.0):
        show_close(f"erf({x!r})", math.erf, x)
    else:
        show(f"erf({x!r})", math.erf, x)

for x in (0.0, -0.0, 0.5, -0.5, 1.0, -1.0, 2.0, 26.5, 28.0, -6.0, INF, NINF, NAN):
    if x in (0.5, -0.5, 1.0, -1.0, 2.0, 26.5):
        show_close(f"erfc({x!r})", math.erfc, x)
    else:
        show(f"erfc({x!r})", math.erfc, x)


# ---- extra stress & boundary tests ----
# >32 non-overlapping partials in fsum
many_partials = [2.0 ** (54 * i - 1050) for i in range(38)]
show("fsum 40 partials", math.fsum, many_partials)
show("fsum 40 partials cancel", math.fsum, many_partials + [-v for v in many_partials])

# >16-dim hypot and dist
show("hypot 25d", math.hypot, *([1.0] * 25))
show("dist 25d", math.dist, [0.0] * 25, [1.0] * 25)

# sumprod transitions: i64 -> bigint -> float -> complex
show("sumprod i64 overflow", math.sumprod, [2**60, 2**60], [2**60, 2**60])
show("sumprod int then float", math.sumprod, [2, 3, 4.5, 5], [10, 20, 2.0, 1.5])
show("sumprod complex", math.sumprod, [1, 2j], [3, 4j])

# prod transitions & generators
show("prod gen", math.prod, (i for i in range(1, 10)))
show("prod bools", math.prod, [True, True, False])
show("prod i64 overflow", math.prod, [2**40, 2**40, 2**40])

# isqrt around 2**128 and 2**256
for base in (2**64, 2**100, 2**128, 2**256):
    sq = base * base
    show(f"isqrt(sq-1) {base.bit_length()}", math.isqrt, sq - 1)
    show(f"isqrt(sq) {base.bit_length()}", math.isqrt, sq)
    show(f"isqrt(sq+1) {base.bit_length()}", math.isqrt, sq + 1)

# frexp/ldexp round-trip
for x in (1.5, -3.75, SUBNORMAL, DBL_MIN, DBL_MAX, 1e-310, -1e-315):
    m, e = math.frexp(x)
    print(f"frexp/ldexp({x!r}):", math.ldexp(m, e) == x)

# arity and kwarg errors
def show_type_msg(label, fn, *args, **kwargs):
    try:
        r = fn(*args, **kwargs)
        print(f"{label}: OK {r!r}")
    except Exception as e:
        msg = str(e)
        if msg.startswith("math."):
            msg = msg[5:]
        print(f"{label}: ERR {type(e).__name__}: {msg}")

for name in ("sin", "cos", "sqrt", "gamma", "erf", "ulp", "isqrt", "factorial"):
    fn = getattr(math, name)
    show_type_msg(f"{name}()", fn)
    show_type_msg(f"{name}(1, 2)", fn, 1, 2)
    show_type_msg(f"{name}(x=1)", fn, x=1)

for name in ("atan2", "copysign", "fmod", "remainder", "pow", "ldexp", "comb", "dist", "sumprod"):
    fn = getattr(math, name)
    show(f"{name}(1)", fn, 1)
    show(f"{name}(1, 2, 3)", fn, 1, 2, 3)
    show(f"{name}(1, x=2)", fn, 1, x=2)

show("perm()", math.perm)
show("perm(1, 2, 3)", math.perm, 1, 2, 3)
show("perm(1, k=2)", math.perm, 1, k=2)

