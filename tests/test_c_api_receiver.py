"""Direct native readers distinguish aliases and live weak references."""
import ctypes as c
import weakref

from c_types import MemberDef, MethodDef, address, from_spec, spec, table


@c.PYFUNCTYPE(c.py_object, c.c_void_p, c.c_void_p)
def shared(obj, unused):
    return c.c_ssize_t.from_address(obj).value > 2


methods = table(MethodDef, [(b"shared", address(shared), 4, None)])
members = table(MemberDef, [(b"__weaklistoffset__", 19, 16, 1, None)])
cls = from_spec(spec("native.Receiver", 24, tp_methods=methods,
                     tp_members=members))
obj = cls()
print(obj.shared())
alias = obj
print(obj.shared())
del alias
print(obj.shared())
ref = weakref.ref(obj)
print(c.c_void_p.from_address(id(obj) + 16).value == id(ref))
del ref
print(c.c_void_p.from_address(id(obj) + 16).value is None)
