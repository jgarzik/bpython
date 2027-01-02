"""Extensions read method definitions and populate docs after creation."""
import ctypes as c

ptr = c.c_void_p
obj = c.py_object
name = c.create_string_buffer(b"sample")
doc = c.create_string_buffer(b"added later")
# METH_NOARGS. The function itself is never invoked.
method = (ptr * 8)(c.addressof(name), c.cast(c.pythonapi.PyObject_Type, ptr), 4)
slots = (ptr * 4)(64, c.addressof(method))


class Spec(c.Structure):
    _fields_ = [("name", c.c_char_p), ("size", c.c_int), ("itemsize", c.c_int),
                ("flags", c.c_int), ("slots", ptr)]


spec = Spec(b"native.WithMethod", 24, 0, 0, c.addressof(slots))
factory = c.pythonapi.PyType_FromSpec
factory.argtypes = ptr,
factory.restype = obj
tp = factory(c.byref(spec))
check = c.pythonapi.PyObject_Type
check.argtypes = obj,
check.restype = obj
for method_obj, offset in ((tp.sample, 40), (tp().sample, 16)):
    print(check(method_obj) is type(method_obj))
    definition = ptr.from_address(id(method_obj) + offset).value
    print(definition == c.addressof(method))
    print(method_obj.__doc__)
    print(method_obj.__text_signature__)
    method[3] = c.addressof(doc)
    print(method_obj.__doc__)
    print(method_obj.__text_signature__)
    method[3] = None

signature = c.create_string_buffer(b"sample($self, /)\n--\n\nlate")
method[3] = c.addressof(signature)
print(tp.sample.__text_signature__, tp().sample.__text_signature__)
