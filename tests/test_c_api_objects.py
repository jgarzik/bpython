"""Objects that pass between Python and C code through the C API."""
import ctypes
import gc
import glob
import sys
import threading
import weakref
from ctypes import (CFUNCTYPE, PYFUNCTYPE, PyDLL, c_char_p, c_int, c_long,
                    c_size_t, c_void_p, py_object, pythonapi)

[PATH] = glob.glob("/usr/lib/python3.12/lib-dynload/_ctypes_test.*.so")
lib = PyDLL(PATH)
append = lib._testfunc_pylist_append
append.argtypes = py_object, py_object
append.restype = c_int


class Thing:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("  del", self.name)


print("append")
items = []
values = [1, -7, 2**40, 2**80, -2**700, 1.5, "a", "\xe4\u20ac", b"xy", (1, 2.5),
          None, True, int, len, [], {}]
for v in values:
    append(items, v)
print(items == values, all(a is b for a, b in zip(items, values)))
try:
    append(5, 1)
except SystemError as e:
    print("SystemError", str(e).split(": ")[-1])
try:
    append((), 1)
except SystemError as e:
    print("SystemError", str(e).split(": ")[-1])

print("large ints next to each other")
for limbs in 35, 75, 107, 155, 219:
    # Such an int fills a block of the allocator to the last word.
    big = 2**(64 * limbs) - 100
    large = sorted([big + i for i in range(40)], key=id)
    # From the last one down, so that each has a neighbour to damage.
    for v in reversed(large):
        append(items, v)
    del v
    print(items[-len(large):] == large[::-1])
    print({sys.getrefcount(large[i]) for i in range(40)})
    del items[-len(large):], large

print("lifetime")
one = Thing("one")
append(items, one)
print(items[-1] is one)
del one
print("in list")
items.pop()
gc.collect()
two = Thing("two")
ref = weakref.ref(two)
append(items, two)
del two
print(ref() is items[-1])
items.clear()
print(ref())

print("pythonapi")
from_long = pythonapi.PyLong_FromLong
from_long.restype = py_object
from_long.argtypes = [c_long]
print([from_long(i) for i in (0, 1, -1, -5, 256, 257, 2**30, -2**62)])
as_long = pythonapi.PyLong_AsLong
as_long.argtypes = [py_object]
as_long.restype = c_long
print([as_long(i) for i in (0, -5, 300, 2**29, -2**30, 2**49, -2**63, True)])
for bad in 2**63, -2**63 - 1, 1.5, "1", None:
    try:
        print(as_long(bad))
    except Exception as e:
        print(type(e).__name__, e)

make = pythonapi.PyBytes_FromStringAndSize
make.restype = py_object
make.argtypes = c_char_p, c_size_t
print(make(b"abc\0def", 5), make(b"abc", 0), make(b"abc", 1))
utf8 = pythonapi.PyUnicode_AsUTF8AndSize
utf8.restype = c_char_p
utf8.argtypes = py_object, c_void_p
size = ctypes.c_ssize_t()
for text in "", "ascii", "\xe4", "\u20ac" * 5, "\U0001f600", "x\xffyyyyyyyyyy":
    print(utf8(text, ctypes.addressof(size)).decode() == text, size.value)
try:
    utf8(b"no", None)
except TypeError as e:
    print("TypeError", e)
try:
    pythonapi.PyNo_Such_Function
except AttributeError as e:
    print("AttributeError", e.args[0].endswith("PyNo_Such_Function"))

print("cast and object pointers with the C API in use")
array = (c_int * 3)(7, 8, 9)
address = ctypes.addressof(array)
print(ctypes.cast(array, c_void_p).value == address)
print(ctypes.cast(address, ctypes.POINTER(c_int))[1])
print(ctypes.cast(0, c_void_p).value, ctypes.cast(None, c_void_p).value)
print(ctypes.string_at(ctypes.cast(b"text", c_void_p)))
for v in 5, 2**40, 1.5, "text", None, items:
    print(py_object(v).value == v, py_object(v))
objects = (py_object * 3)(1, 2.5, "x")
print(list(objects))
print(ctypes._cast is not None, ctypes.cast(objects, c_void_p).value != 0)

print("argument formats")
parse = pythonapi.PyArg_ParseTuple
parse.restype = c_int


def parsed(values, form, *places):
    try:
        parse(py_object(values), c_char_p(form), *places)
    except (SystemError, TypeError):
        return "refused"
    return "parsed"


text, number = c_char_p(b"old"), c_int(77)
first, second = ctypes.byref(text), ctypes.byref(number)
print(parsed(("new", 5), b"si:name", first, second), text.value, number)
print(parsed((), b"|s", first), text.value)
print(parsed((5,), b"?", first), parsed(("new",), b"s%", first))
# The size is a Py_ssize_t only for modules that say so, and these do not.
print(parsed(("new",), b"s#", first, second), number)
# The place in front of an object is the type that it must have.
print(parsed((5,), b"O!", py_object(str), first), str)

print("callbacks")
callback = PYFUNCTYPE(py_object, py_object)(lambda v: [v, v])
print(callback(5), callback("text"), callback(None))
swap = CFUNCTYPE(py_object, c_int)(lambda n: n * 3)
print([swap(i) for i in (0, 10, 100, 2**29)])
kept = Thing("kept")
print(callback(kept)[0] is kept)
del kept
gc.collect()

print("threads")
shared = []
barrier = threading.Barrier(4)


def work(k):
    barrier.wait()
    for i in range(3000):
        append(shared, (k, i))
        append(shared, i * 2.5)
        assert as_long(k * i) == k * i


threads = [threading.Thread(target=work, args=(k,)) for k in range(4)]
interval = sys.getswitchinterval()
sys.setswitchinterval(0.0001)
for t in threads:
    t.start()
for t in threads:
    t.join()
sys.setswitchinterval(interval)
print(len(shared), len({v for v in shared if type(v) is tuple}))
for k in range(4):
    mine = [v[1] for v in shared if type(v) is tuple and v[0] == k]
    assert mine == list(range(3000))
