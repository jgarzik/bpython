"""Code points, string operations and byte conversions in the native ABI."""
from ctypes import (byref, c_char_p, c_int, c_ssize_t, c_ubyte, c_uint, c_ushort,
                    c_void_p, py_object, pythonapi)


def api(name, result, *args):
    f = pythonapi[name]
    f.restype = result
    f.argtypes = args
    return f


def text(suffix, *types, result=py_object):
    return api("PyUnicode_" + suffix, result, *types)


for suffix in ("Alpha", "Lowercase", "Uppercase", "Titlecase", "Digit",
               "DecimalDigit", "Numeric", "Whitespace"):
    check = api("_PyUnicode_Is" + suffix, c_int, c_uint)
    print(suffix, [check(ord(ch)) for ch in "Aa9\u01c5½²ß中٣\t\u2003😀"])
spaces = (c_ubyte * 128).in_dll(pythonapi, "_Py_ascii_whitespace")
print([n for n in range(128) if spaces[n]])
s = "a\0bc€😀"
print(text("GetLength", py_object, result=c_ssize_t)(s))
print(text("FromObject", py_object)(s) is s)
print(text("Concat", py_object, py_object)(s, "!"))
print(text("Compare", py_object, py_object, result=c_int)(s, "x"))
print(text("Contains", py_object, py_object, result=c_int)(s, "c€"))
print(text("Format", py_object, py_object)("%s%d", ("str", 5)))
print(text("Substring", py_object, c_ssize_t, c_ssize_t)(s, 2, 30))
print(text("Replace", py_object, py_object, py_object, c_ssize_t)(
    s, "", "x", 3))
for direction in (1, -1):
    print(text("Tailmatch", py_object, py_object, c_ssize_t, c_ssize_t,
               c_int, result=c_ssize_t)(s, "bc", 2, -1, direction))
intern = text("InternFromString", c_char_p)
print(intern(b"name42") is intern(b"name42"))
print(text("FromStringAndSize", c_char_p, c_ssize_t)(s.encode(), 4))
print(text("AsUTF8String", py_object)(s))
print(text("AsASCIIString", py_object)("abc"))
print(text("AsLatin1String", py_object)("ä"))
print(text("AsEncodedString", py_object, c_char_p, c_char_p)(
    s, b"ascii", b"replace"))
print(text("Decode", c_char_p, c_ssize_t, c_char_p, c_char_p)(
    b"\xff", 1, b"latin1", None))
print(text("FromEncodedObject", py_object, c_char_p, c_char_p)(
    bytearray(s.encode()), None, None))
ucs4 = (c_uint * (len(s) + 1))()
write = text("AsUCS4", py_object, c_void_p, c_ssize_t, c_int, result=c_void_p)
write(s, byref(ucs4), len(ucs4), 1)
print(list(ucs4))
print(text("FromKindAndData", c_int, c_void_p, c_ssize_t)(
    4, byref(ucs4), len(s)))
copy = text("AsUCS4Copy", py_object, result=c_void_p)(s)
print(list((c_uint * len(ucs4)).from_address(copy)))
api("PyMem_Free", None, c_void_p)(copy)
for kind, unit, codes in ((1, c_ubyte, [0, 128, 255]),
                          (2, c_ushort, [65, 0x20AC])):
    raw = (unit * len(codes))(*codes)
    print(text("FromKindAndData", c_int, c_void_p, c_ssize_t)(
        kind, byref(raw), len(raw)))
try:
    write(s, byref(ucs4), 1, 1)
except SystemError as exc:
    print(exc, ucs4[0])
try:
    text("FromStringAndSize", c_char_p, c_ssize_t)(b"\xff", 1)
except UnicodeDecodeError as exc:
    print(exc.encoding, exc.start, exc.end)
