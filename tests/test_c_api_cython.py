"""Conversion and lookup APIs used by generated Cython extensions."""
import ctypes as c

utf8 = c.pythonapi.PyUnicode_AsUTF8
utf8.argtypes = c.py_object,
utf8.restype = c.c_char_p
print(utf8("µs"))

pop = c.pythonapi._PyDict_Pop
pop.argtypes = c.py_object, c.py_object, c.c_void_p
pop.restype = c.py_object
d = {"x": 23}
print(pop(d, "x", None), d)
try:
    pop(d, "x", None)
except KeyError as exc:
    print(exc.args)
pop.argtypes = (c.py_object,) * 3
print(pop(d, "x", "absent"))

encode = c.pythonapi._PyLong_AsByteArray
encode.argtypes = c.py_object, c.c_void_p, c.c_size_t, c.c_int, c.c_int
for n in (-65537, -32768, -1, 0, 32767, 32768, 65535, 65536, 2**72 + 3):
    for little in (0, 1):
        for signed in (0, 1):
            buf = (c.c_ubyte * 2)(17, 17)
            try:
                print(encode(n, buf, 2, little, signed), bytes(buf))
            except OverflowError as exc:
                print(str(exc), bytes(buf))
