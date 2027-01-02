"""Prefix and end pointer handling in native numeric conversion."""
import ctypes as c

text = c.c_char_p
tail = text()
for name, result in (("PyOS_strtol", c.c_long), ("PyOS_strtoul", c.c_ulong)):
    parse = c.pythonapi[name]
    parse.argtypes = text, c.POINTER(text), c.c_int
    parse.restype = result
    for data, base in ((b"  -42x", 10), (b"0b101!", 0), (b"0o11", 8),
                       (b"0x10", 16), (b"0123", 0), (b"0x", 0),
                       (b"z!", 36), (b"9" * 50, 10), (b"-" + b"9" * 50, 10)):
        print(parse(data, c.byref(tail), base), tail.value)

parse = c.pythonapi.PyOS_string_to_double
parse.argtypes = text, c.POINTER(text), c.py_object
parse.restype = c.c_double
for data in (b"1.25e2", b" 12", b"nan", b"-inf", b"1e500", b"3,14",
             b"0x1p2", b"1e-", b""):
    for end in (None, c.byref(tail)):
        try:
            print(parse(data, end, OverflowError), tail.value if end else None)
        except Exception as exc:
            print(type(exc).__name__)
