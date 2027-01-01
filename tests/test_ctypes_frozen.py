"""The native frozen tables agree with _imp, including package aliases."""
import _imp
import ctypes as c
import marshal


class Frozen(c.Structure):
    _fields_ = [
        ("name", c.c_char_p),
        ("code", c.c_void_p),
        ("size", c.c_int),
        ("is_package", c.c_int),
        ("get_code", c.c_void_p),
    ]


names = []
for group in ("Bootstrap", "Stdlib", "Test"):
    table = c.POINTER(Frozen).in_dll(c.pythonapi, "_PyImport_Frozen" + group)
    for i in range(len(_imp._frozen_module_names()) + 1):
        entry = table[i]
        if entry.name is None:
            break
        name = entry.name.decode("ascii")
        names.append(name)
        assert bool(entry.is_package) == _imp.is_frozen_package(name)
        if entry.size:
            data = c.string_at(entry.code, entry.size)
            code = marshal.loads(data)
            assert code.co_filename == _imp.get_frozen_object(name).co_filename
        else:
            assert entry.get_code
    else:
        raise AssertionError("missing frozen table sentinel")
    print(group, i)

assert names == _imp._frozen_module_names()
