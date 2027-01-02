"""Check datetime.h offsets as read by extension macros."""
from ctypes import c_int, c_void_p, py_object, pythonapi, string_at
from datetime import date, datetime, time, timedelta, timezone


class Sub(datetime):
    pass


# Force a native pointer to exist while reading each object's data.
touch = pythonapi.PyObject_Type
touch.argtypes = py_object,
touch.restype = py_object
for value in (date(2024, 2, 29), time(1, 2, 3, 0x070809, fold=1),
              time(8, tzinfo=timezone.utc), datetime(1970, 1, 1),
              Sub(2001, 3, 4, 5, 6, 7, 123456, timezone.utc, fold=1),
              timedelta(days=-9, seconds=103, microseconds=98)):
    assert touch(value) is type(value)
    base = id(value)
    if isinstance(value, timedelta):
        print([c_int.from_address(base + i).value for i in (24, 28, 32)])
        continue
    is_dt = isinstance(value, datetime)
    size = 10 if is_dt else 6 if isinstance(value, time) else 4
    print(string_at(base + 25, size).hex())
    if size != 4:
        print(string_at(base + 25 + size, 1).hex())
        has_zone = bool(string_at(base + 24, 1)[0])
        print(has_zone)
        if has_zone:
            zone = c_void_p.from_address(base + (40 if is_dt else 32))
            print(zone.value == id(value.tzinfo))
