"""Create an auxiliary module with a definition and execute its slots."""
import ctypes as c
from importlib.machinery import ModuleSpec

obj = c.py_object
ptr = c.c_void_p
create = c.pythonapi.PyModule_FromDefAndSpec2
create.argtypes = ptr, obj, c.c_int
create.restype = obj
execute = c.pythonapi.PyModule_ExecDef
execute.argtypes = obj, ptr
execute.restype = c.c_int


@c.PYFUNCTYPE(c.c_int, obj)
def init(module):
    module.answer = 42
    return 0


slots = (ptr * 4)(2, c.cast(init, ptr))
name = c.create_string_buffer(b"inner")
# PyModuleDef_HEAD_INIT, m_name, m_doc, m_size, m_methods, m_slots, hooks
definition = (ptr * 13)(1, 0, 0, 0, 0, c.addressof(name), 0, 4, 0,
                        c.addressof(slots))
m = create(definition, ModuleSpec("sample.inner", None), 1013)
print(m.__name__, hasattr(m, "answer"))
print(execute(m, definition), m.answer)
del m
