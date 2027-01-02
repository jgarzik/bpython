"""The datetime capsule must also work after importing datetime before C."""
import datetime as dt
import ctypes as ct

load = ct.pythonapi.PyCapsule_Import
load.argtypes = ct.c_char_p, ct.c_int
load.restype = ct.c_void_p
address = load(b"datetime.datetime_CAPI", 0)
api = (ct.c_void_p * 15).from_address(address)

for pointer, value in zip(api, (dt.date, dt.datetime, dt.time, dt.timedelta,
                               dt.tzinfo, dt.UTC)):
    print(pointer == id(value))

i = ct.c_int
o = ct.py_object
p = ct.c_void_p


def constructor(slot, *types):
    return ct.PYFUNCTYPE(o, *types)(api[slot])


date = constructor(6, i, i, i, o)
datetime = constructor(7, i, i, i, i, i, i, i, o, o)
time = constructor(8, i, i, i, i, o, o)
delta = constructor(9, i, i, i, i, o)
zone = constructor(10, o, p)
stamp = constructor(11, o, o, o)
day = constructor(12, o, o)
fold_dt = constructor(13, i, i, i, i, i, i, i, o, i, o)
fold_time = constructor(14, i, i, i, i, o, i, o)
print(date(2024, 2, 29, dt.date))
print(datetime(2024, 2, 29, 12, 34, 56, 789, dt.UTC, dt.datetime))
print(time(1, 2, 3, 4, None, dt.time))
print(delta(1, -1, -2, 1, dt.timedelta))
print(zone(dt.timedelta(0), None) is dt.UTC)
name = "named"
print(zone(dt.timedelta(hours=2), id(name)))
print(stamp(dt.datetime, (0,), {"tz": dt.UTC}))
print(day(dt.date, (0,)) == dt.date.fromtimestamp(0))
print(repr(fold_dt(2000, 1, 1, 1, 2, 3, 4, None, 1, dt.datetime)))
print(repr(fold_time(1, 2, 3, 4, dt.UTC, 1, dt.time)))
try:
    date(2023, 2, 29, dt.date)
except ValueError as exc:
    print(exc)


class Derived(dt.datetime):
    @classmethod
    def fromtimestamp(cls, *args, **kwargs):
        raise AssertionError("native constructor called Python override")


print(stamp(Derived, (0,), {"tz": dt.UTC}))
