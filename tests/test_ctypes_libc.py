"""ctypes against the C library: calls, data, pointers and callbacks."""
import array
import ctypes
import gc
import io

libc = ctypes.CDLL(None)


def show_error(fn, *args):
    try:
        print(fn(*args))
    except Exception as exc:
        print(type(exc).__name__, exc)


# Simple values and calls.
print(ctypes.c_int(5), ctypes.c_int(-1).value, ctypes.c_uint(-1).value)
print(ctypes.c_double(1.5), ctypes.c_char(b"x"), ctypes.c_wchar("\xe9"))
print(libc.abs(-5), libc.strlen(b"hello"))
libc.atof.restype = ctypes.c_double
print(libc.atof(b"2.5"))
libc.snprintf.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
text = ctypes.create_string_buffer(50)
count = libc.snprintf(text, 50, b"%d %s %.2f", 3, b"q", ctypes.c_double(1.25))
print(count, text.value)
show_error(libc.strlen, 1.5)
print(hasattr(libc, "abs"), hasattr(libc, "no_such_function_here"))


# Structures, arrays, pointers and callbacks.
class Point(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int), ("y", ctypes.c_double), ("n", ctypes.c_char * 4)]


point = Point(1, 2.5, b"ab")
print(point.x, point.y, point.n, ctypes.sizeof(Point))
print(Point.x, Point.y, Point.n)
numbers = (ctypes.c_int * 5)(3, 1, 4, 1, 5)
print(list(numbers), numbers[1:3], numbers[::-1], len(numbers))

IntPointer = ctypes.POINTER(ctypes.c_int)
Compare = ctypes.CFUNCTYPE(ctypes.c_int, IntPointer, IntPointer)
libc.qsort(numbers, 5, ctypes.sizeof(ctypes.c_int),
           Compare(lambda a, b: a[0] - b[0]))
print(list(numbers))

nine = ctypes.pointer(ctypes.c_int(9))
print(nine.contents, nine[0], bool(nine), bool(IntPointer()))
data = ctypes.create_string_buffer(b"abc", 10)
print(data.raw, data.value, ctypes.sizeof(data))
ctypes.memmove(data, b"xyz", 3)
print(data.value, ctypes.string_at(data), ctypes.string_at(data, 2))
print(ctypes.wstring_at(ctypes.create_unicode_buffer("h\xe9llo")))
print(ctypes.cast(data, ctypes.c_char_p).value)
print(ctypes.cast(data, ctypes.POINTER(ctypes.c_ubyte))[0])
print(memoryview(numbers).format, memoryview(point).format)


# C data that shares the memory of a Python object.
shared = bytearray(b"hello world, this is it")
tail = memoryview(shared)[3:]
word = (ctypes.c_char * 5).from_buffer(shared, 6)
word[0] = b"W"
shared[7] = ord("O")
print(word.raw, shared, bytes(tail), tail[3])
show_error(shared.append, 3)
del word, tail
gc.collect()
shared += b"zz" * 50
print(len(shared), shared[:30])
del shared[:20]
print(shared[:10])
shared.clear()
shared.extend(b"new")
print(shared)

ints = array.array("i", [1, 2, 3])
view = (ctypes.c_int * 3).from_buffer(ints)
view[1] = 99
ints[0] = -7
print(ints, list(view), ints.tobytes() == bytes(view))
del view
ints.extend([4, 5])
ints.reverse()
print(ints, ints.pop(), sum(ints), sorted(ints), ints[1:3], ints + ints)

stream = io.BytesIO(b"abcdef")
window = stream.getbuffer()
short = ctypes.c_short.from_buffer(window, 2)
short.value = 0x4141
print(short, stream.getvalue())
del short
window.release()
stream.write(b"123456789")
print(stream.getvalue())


class Exporter:
    def __init__(self):
        self.data = bytearray(4)

    def __buffer__(self, flags):
        return memoryview(self.data)


exporter = Exporter()
ctypes.c_int.from_buffer(exporter).value = 0x01020304
print(exporter.data)

digits = bytearray(b"0123456789")
raw = (ctypes.c_char * 10).from_buffer(digits)
print(digits.find(b"5"), digits.split(b"5"), b"34" in digits, digits[::2])
print(digits.hex(), digits * 2, digits + b"x", int(digits), digits.decode())
digits[2:4] = b"xy"
digits.reverse()
memoryview(digits)[:2] = b"QQ"
print(raw.raw, digits)
