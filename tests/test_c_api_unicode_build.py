"""Construct strings by writing CPython 3.12 character buffers from C."""
import ctypes as ct


def api(name, result, *args):
    f = ct.pythonapi[name]
    f.restype = result
    f.argtypes = args
    return f


obj = ct.py_object
ptr = ct.c_void_p
size = ct.c_ssize_t
char = ct.c_uint
decode = api("PyUnicode_DecodeUTF8", obj, ct.c_char_p, size, ct.c_char_p)
ordinal = api("PyUnicode_FromOrdinal", obj, ct.c_int)
find = api("PyUnicode_FindChar", size, obj, char, size, size, ct.c_int)
join = api("PyUnicode_Join", obj, obj, obj)
intern = api("PyUnicode_InternInPlace", None, ct.POINTER(ptr))
create = api("PyUnicode_New", ptr, size, char)
resize = api("PyUnicode_Resize", ct.c_int, ct.POINTER(ptr), size)
copy = api("_PyUnicode_FastCopyCharacters", None, ptr, size, obj, size, size)
read = api("PyUnicode_FromObject", obj, ptr)
length = api("PyUnicode_GetLength", size, ptr)
drop = api("Py_DecRef", None, ptr)


def data(at):
    # PyUnicode_DATA handles both inline and separate character arrays.
    state = char.from_address(at + 32).value
    if state & 32:
        return at + (40 if state & 64 else 56)
    return ptr.from_address(at + 56).value


print(repr(decode(b"a\x00\xff", 3, b"replace")))
print(repr(decode(b"\xc3\xa9!", 2, None)))
print(repr(join("/", iter(["a", "β", "😀"]))))
for code in (0, 233, 0xd800, 0x1f600, -1, 0x110000):
    try:
        print(ascii(ordinal(code)))
    except ValueError as exc:
        print(exc)
for direction in (1, 0, -1):
    for a, b in ((0, 12), (-4, -1), (100, 1), (-100, 0)):
        print(find("α😀β😀α", 0x1f600, a, b, direction))

for raw in ("abc", "déf", "δxy", "😀xy"):
    p = ptr(create(3, max(map(ord, raw))))
    print(length(p))
    kind = (char.from_address(p.value + 32).value >> 2) & 7
    unit = {1: ct.c_ubyte, 2: ct.c_ushort, 4: char}[kind]
    unit.from_address(data(p.value)).value = ord(raw[0])
    copy(p, 1, raw, 1, 2)
    print(resize(ct.byref(p), 8))
    copy(p, 3, "12345", 0, 5)
    print(read(p))
    print(resize(ct.byref(p), 2), read(p))
    print(resize(ct.byref(p), 0), repr(read(p)))
    drop(p)

for n, maximum in ((-1, 0), (1, 0x110000)):
    try:
        create(n, maximum)
    except SystemError as exc:
        print(exc)

p = ptr(create(6, 127))
copy(p, 0, "shared", 0, 6)
q = ptr(create(6, 127))
copy(q, 0, "shared", 0, 6)
intern(ct.byref(p))
intern(ct.byref(q))
print(p.value == q.value, read(p))
print(resize(ct.byref(q), 4), read(p), read(q))
drop(p)
drop(q)

# Reading the length must leave the native buffer open for direct writes.
p = ptr(create(4, 127))
print(length(p))
ct.memmove(data(p.value), b"text", 4)
print(read(p))
drop(p)

# A failed resize keeps the caller's original reference intact.
p = ptr(create(3, 127))
copy(p, 0, "abc", 0, 3)
old = p.value
try:
    resize(ct.byref(p), -1)
except SystemError:
    print(old == p.value, read(p))
drop(p)
