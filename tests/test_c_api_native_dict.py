"""The attribute machinery must find the dict installed by tp_new."""
import ctypes as c
from c_types import MemberDef, from_spec, spec, table

members = table(MemberDef, [(b"__dictoffset__", 19, 16, 1, None),
                            (b"mapping", 16, 16, 0, None)])
cls = from_spec(spec("native.Mapping", 24, tp_members=members))
instance = cls()
instance.mapping = {"first": 1}
print(getattr(instance, "first", None))
instance.second = 2
print(instance.mapping)
set_dict = c.pythonapi.PyObject_GenericSetDict
set_dict.argtypes = c.py_object, c.py_object, c.c_void_p
print(set_dict(instance, {"third": 3}, None))
print(instance.mapping, getattr(instance, "third", None))
