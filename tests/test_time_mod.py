"""Comprehensive differential tests for the native `time` module."""

import sys
import time


def check_err(label, fn, *args):
    try:
        r = fn(*args)
        print(label, "OK:", repr(r))
    except Exception as e:
        print(label, f"{type(e).__name__}: {e}")


class Idx:
    def __init__(self, v):
        self.v = v

    def __index__(self):
        return self.v


class Flt:
    def __init__(self, v):
        self.v = v

    def __float__(self):
        return self.v


class MyStr(str):
    pass


# --- constants & struct_time --------------------------------------------
print("_STRUCT_TM_ITEMS:", time._STRUCT_TM_ITEMS)
print("tz types:", type(time.timezone).__name__, type(time.altzone).__name__,
      type(time.daylight).__name__, type(time.tzname).__name__,
      len(time.tzname), all(isinstance(x, str) for x in time.tzname))
print("tz values:", time.timezone, time.altzone, time.daylight, time.tzname)

print("struct_time meta:", time.struct_time.n_sequence_fields,
      time.struct_time.n_fields, time.struct_time.n_unnamed_fields)

st9 = time.struct_time((2024, 2, 29, 12, 34, 56, 3, 60, 0))
print("st9:", repr(st9), len(st9), st9[0], st9[-1], st9[:3])
print("st9 fields:", st9.tm_year, st9.tm_mon, st9.tm_mday, st9.tm_hour,
      st9.tm_min, st9.tm_sec, st9.tm_wday, st9.tm_yday, st9.tm_isdst,
      st9.tm_zone, st9.tm_gmtoff)
print("st9 eq tuple:", st9 == (2024, 2, 29, 12, 34, 56, 3, 60, 0))

st11 = time.struct_time((2026, 9, 10, 12, 0, 0, 3, 253, 0, "UTC", 0))
print("st11:", len(st11), st11.tm_zone, st11.tm_gmtoff)

st_dict = time.struct_time(
    (2024, 1, 1, 0, 0, 0, 0, 1, 0), {"tm_zone": "EST", "tm_gmtoff": -18000}
)
print("st_dict:", len(st_dict), st_dict.tm_zone, st_dict.tm_gmtoff)

try:
    st9.tm_year = 2025
except AttributeError as e:
    print("readonly:", e)

check_err("st short", time.struct_time, (1, 2, 3))
check_err("st long", time.struct_time, (0,) * 12)

# --- clocks -------------------------------------------------------------
for name in ("time", "monotonic", "perf_counter", "process_time",
             "thread_time"):
    f = getattr(time, name)
    g = getattr(time, name + "_ns")
    a = g()
    b = f()
    c = g()
    print("clock", name, type(a) is int, type(b) is float,
          a >= 0, b >= 0.0, a <= c,
          (a / 1e9) - 0.1 <= b <= (c / 1e9) + 0.1)
    try:
        f(1)
    except TypeError:
        print("clock arity", name, "TypeError")
    try:
        g(1)
    except TypeError:
        print("clock arity", name + "_ns", "TypeError")

t_now = time.time()
t_ns = time.time_ns()
print("wall sanity:", t_now > 1600000000.0, t_now < 4000000000.0,
      t_ns > 10**18, abs(t_ns / 1e9 - t_now) < 1.0)

prev = time.monotonic_ns()
mono_ok = True
for _ in range(200):
    cur = time.monotonic_ns()
    if cur < prev:
        mono_ok = False
    prev = cur
print("monotonic loop:", mono_ok)

# --- get_clock_info -----------------------------------------------------
for name in ("time", "monotonic", "perf_counter", "process_time",
             "thread_time"):
    ci = time.get_clock_info(name)
    print("ci", name, type(ci).__name__, type(ci).__module__,
          isinstance(ci.implementation, str) and len(ci.implementation) > 0,
          ci.monotonic, ci.adjustable,
          isinstance(ci.resolution, float) and 0.0 < ci.resolution <= 1.0)

ci1 = time.get_clock_info("monotonic")
ci2 = time.get_clock_info("monotonic")
print("ci distinct/eq:", ci1 is not ci2, ci1 == ci2)
ci1.resolution = 2.0
print("ci mutable:", ci1.resolution, ci2.resolution)
print("ci str subclass:",
      isinstance(time.get_clock_info(MyStr("perf_counter")).implementation,
                 str))

for bad in ("nope", "", "MONOTONIC", "time\0junk", "\0"):
    check_err(f"ci bad {bad!r}", time.get_clock_info, bad)
for bad in (5, None, b"time", ("time",)):
    check_err(f"ci type {type(bad).__name__}", time.get_clock_info, bad)
check_err("ci 0 args", time.get_clock_info)
check_err("ci 2 args", time.get_clock_info, "time", "extra")

# --- sleep --------------------------------------------------------------
print("sleep 0:", time.sleep(0), time.sleep(0.0), time.sleep(-0.0),
      time.sleep(False), time.sleep(Idx(0)))
t0 = time.monotonic()
time.sleep(0.01)
t1 = time.monotonic()
print("sleep 0.01 advances:", t1 > t0, (t1 - t0) < 5.0)

for label, val in (
    ("neg int", -1),
    ("neg float", -0.5),
    ("neg tiny", -1e-12),
    ("nan", float("nan")),
    ("inf", float("inf")),
    ("-inf", -float("inf")),
    ("1e300", 1e300),
    ("-1e300", -1e300),
    ("9.3e9", 9.3e9),
    ("10**10", 10**10),
    ("2**63", 2**63),
    ("-2**63", -(2**63)),
    ("str", "x"),
    ("None", None),
    ("Flt", Flt(0.0)),
):
    check_err(f"sleep {label}", time.sleep, val)

# --- gmtime & localtime -------------------------------------------------
for ts in (0, 1, -1, -86400, 86400, 1.9, -0.1, -1.5, 951782400,
           1709164800, 1735689599, -2203891200, 2**40):
    g = time.gmtime(ts)
    print(f"gmtime({ts}):", tuple(g), g.tm_zone, g.tm_gmtoff)

print("gmtime Idx(5):", tuple(time.gmtime(Idx(5))))
print("gmtime():", type(time.gmtime()).__name__,
      type(time.gmtime(None)).__name__)
print("localtime():", type(time.localtime()).__name__,
      type(time.localtime(None)).__name__)
print("localtime(0):", tuple(time.localtime(0)),
      time.localtime(0).tm_gmtoff)

for fn in (time.gmtime, time.localtime, time.ctime):
    for label, val in (
        ("nan", float("nan")),
        ("inf", float("inf")),
        ("2**63", 2**63),
        ("-2**63", -(2**63)),
        ("2**60", 2**60),
        ("str", "a"),
        ("Flt", Flt(1.5)),
    ):
        check_err(f"{fn.__name__} {label}", fn, val)

# --- mktime round-trips & normalization ---------------------------------
for ts in (0, 86400, -86400, 951782400, 1700000000, 1709164800, 1720000000):
    lt = time.localtime(ts)
    rt = time.mktime(lt)
    print(f"mktime roundtrip {ts}:", rt, rt == float(ts))

print("mktime norm mon13:",
      time.mktime((2024, 13, 1, 0, 0, 0, 0, 0, -1))
      == time.mktime((2025, 1, 1, 0, 0, 0, 0, 0, -1)))
print("mktime norm day0:",
      time.mktime((2024, 3, 0, 0, 0, 0, 0, 0, -1))
      == time.mktime((2024, 2, 29, 0, 0, 0, 0, 0, -1)))
print("mktime norm sec-1:",
      time.mktime((2024, 1, 1, 0, 0, -1, 0, 0, -1))
      == time.mktime((2023, 12, 31, 23, 59, 59, 0, 0, -1)))

for label, val in (
    ("badtype", 42),
    ("None", None),
    ("short", (1,) * 8),
    ("str item", ("a",) * 9),
    ("big year", (2**40, 1, 1, 0, 0, 0, 0, 1, 0)),
    ("min year", (-2**31, 1, 1, 0, 0, 0, 0, 1, 0)),
    ("neg big", (-2**40,) * 9),
):
    check_err(f"mktime {label}", time.mktime, val)

# --- asctime & ctime ----------------------------------------------------
print("asctime epoch:", repr(time.asctime(time.gmtime(0))))
print("asctime 2digit:",
      repr(time.asctime((2024, 1, 15, 13, 5, 9, 0, 15, 0))))
print("asctime yr5:", repr(time.asctime((5, 3, 4, 5, 6, 7, 4, 63, 0))))
print("asctime zero norm:",
      repr(time.asctime((2024, 0, 0, 0, 0, 0, 0, 0, 0))))
print("asctime():", type(time.asctime()).__name__, len(time.asctime()))
print("ctime(0):", repr(time.ctime(0)))
print("ctime(1700000000):", repr(time.ctime(1700000000)))
print("ctime():", type(time.ctime()).__name__,
      type(time.ctime(None)).__name__)

for label, val in (
    ("None", None),
    ("int", 1),
    ("short", (1,) * 8),
    ("mon13", (2024, 13, 1, 0, 0, 0, 0, 1, 0)),
    ("mday32", (2024, 1, 32, 0, 0, 0, 0, 1, 0)),
    ("hour24", (2024, 1, 1, 24, 0, 0, 0, 1, 0)),
    ("min60", (2024, 1, 1, 0, 60, 0, 0, 1, 0)),
    ("sec62", (2024, 1, 1, 0, 0, 62, 0, 1, 0)),
    ("wday-2", (2024, 1, 1, 0, 0, 0, -2, 1, 0)),
    ("yday367", (2024, 1, 1, 0, 0, 0, 0, 367, 0)),
):
    check_err(f"asctime {label}", time.asctime, val)

# --- strftime -----------------------------------------------------------
cases = [
    ("epoch", time.gmtime(0)),
    ("2024-01-01", time.struct_time((2024, 1, 1, 13, 5, 9, 0, 1, 0))),
    ("2024-12-31", time.struct_time((2024, 12, 31, 0, 0, 0, 1, 366, -1))),
    ("2023-01-01", time.struct_time((2023, 1, 1, 0, 0, 0, 6, 1, 0))),
    ("1999-12-31", time.struct_time((1999, 12, 31, 23, 59, 59, 4, 365, 0))),
    ("yr5", time.struct_time((5, 3, 4, 5, 6, 7, 4, 63, 0))),
]
fmts = [
    "%a %A %b %B %c",
    "%C %d %D %e %F",
    "%G %g %V %u %w %U %W",
    "%H %I %j %m %M %p %r %R %S %T %x %X %y %Y",
    "%% %n %t %z|%Z|%Q",
    "%Y\u5e74%m\u6708%d\u65e5",
]
for label, tup in cases:
    for fmt in fmts:
        print(f"strftime {label} {fmt!r}:", repr(time.strftime(fmt, tup)))

print("strftime no tup:", len(time.strftime("%Y-%m-%d")) >= 8)
check_err("strftime bad fmt", time.strftime, 123)
check_err("strftime bad tup", time.strftime, "%Y", None)
check_err("strftime short tup", time.strftime, "%Y", (1,) * 8)
check_err("strftime mon13", time.strftime, "%Y",
          (2024, 13, 1, 0, 0, 0, 0, 1, 0))

# --- strptime -----------------------------------------------------------
for args in (
    ("2024-01-15", "%Y-%m-%d"),
    ("2024-06-30 13:45:01", "%Y-%m-%d %H:%M:%S"),
    ("Mon Jan 15 10:00:00 2024",),
    ("2024-02-29 12:30 AM", "%Y-%m-%d %I:%M %p"),
    ("2024-02-29 12:30 PM", "%Y-%m-%d %I:%M %p"),
    ("2024-02-29 03:15 PM", "%Y-%m-%d %I:%M %p"),
    ("68-01-01", "%y-%m-%d"),
    ("69-12-31", "%y-%m-%d"),
    ("2024 060", "%Y %j"),
    ("1999-12-31", "%Y-%m-%d"),
):
    r = time.strptime(*args)
    print(f"strptime{args!r}:", repr(r), r.tm_zone, r.tm_gmtoff)

print("roundtrip:",
      time.strftime("%Y-%m-%d", time.strptime("1999-12-31", "%Y-%m-%d")))

for label, args in (
    ("mismatch", ("nope", "%Y")),
    ("bad dir", ("2024", "%Q")),
    ("trailing", ("2024-01-15", "%Y-%m")),
    ("bad leap", ("2023-02-29", "%Y-%m-%d")),
):
    check_err(f"strptime {label}", time.strptime, *args)

# A final unmatched percent is literal in the updated _strptime.
if sys.implementation.name != "cpython" or sys.version_info >= (3, 12, 8):
    for suffix in ("%", "%%", "%%%"):
        data = "2024" + ("%%" if suffix == "%%%" else "%")
        assert time.strptime(data, "%Y" + suffix).tm_year == 2024
    try:
        time.strptime("2024", "%")
    except ValueError as exc:
        assert str(exc) == "time data '2024' does not match format '%'"
    else:
        raise AssertionError("expected a mismatch")

print("ALL DONE")
