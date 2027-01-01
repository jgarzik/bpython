"""What the tests of types from C have in common: the structs of a type's
definition, and a function that fills them in."""
import re
from ctypes import (CFUNCTYPE, POINTER, PYFUNCTYPE, Structure, c_char_p, c_int,
                    c_ssize_t, c_uint, c_void_p, cast, py_object, pythonapi)

o = py_object
p = c_void_p

DEFAULT, BASETYPE, HAVE_GC = 0, 1 << 10, 1 << 14
IMMUTABLE, NO_INSTANCES = 1 << 8, 1 << 7

SLOTS = {name: number for number, name in enumerate("""
    bf_getbuffer bf_releasebuffer mp_ass_subscript mp_length mp_subscript
    nb_absolute nb_add nb_and nb_bool nb_divmod nb_float nb_floor_divide
    nb_index nb_inplace_add nb_inplace_and nb_inplace_floor_divide
    nb_inplace_lshift nb_inplace_multiply nb_inplace_or nb_inplace_power
    nb_inplace_remainder nb_inplace_rshift nb_inplace_subtract
    nb_inplace_true_divide nb_inplace_xor nb_int nb_invert nb_lshift
    nb_multiply nb_negative nb_or nb_positive nb_power nb_remainder nb_rshift
    nb_subtract nb_true_divide nb_xor sq_ass_item sq_concat sq_contains
    sq_inplace_concat sq_inplace_repeat sq_item sq_length sq_repeat tp_alloc
    tp_base tp_bases tp_call tp_clear tp_dealloc tp_del tp_descr_get
    tp_descr_set tp_doc tp_getattr tp_getattro tp_hash tp_init tp_is_gc tp_iter
    tp_iternext tp_methods tp_new tp_repr tp_richcompare tp_setattr
    tp_setattro tp_str tp_traverse tp_members tp_getset tp_free
    nb_matrix_multiply nb_inplace_matrix_multiply am_await am_aiter am_anext
    tp_finalize am_send""".split(), 1)}

UNARY = PYFUNCTYPE(o, o)
BINARY = PYFUNCTYPE(o, o, o)
TERNARY = PYFUNCTYPE(o, o, o, o)
STATUS2 = PYFUNCTYPE(c_int, o, o)
SIZE = PYFUNCTYPE(c_ssize_t, o)
INDEXED = PYFUNCTYPE(o, o, c_ssize_t)
# NULL is among the arguments, so they are addresses.
SET = PYFUNCTYPE(c_int, o, o, p)
CALL = PYFUNCTYPE(o, o, o, p)
INIT = PYFUNCTYPE(c_int, o, o, p)
VISIT = CFUNCTYPE(c_int, p, p)


class Slot(Structure):
    _fields_ = [("slot", c_int), ("value", p)]


class Spec(Structure):
    _fields_ = [("name", c_char_p), ("basicsize", c_int), ("itemsize", c_int),
                ("flags", c_uint), ("slots", POINTER(Slot))]


class MethodDef(Structure):
    _fields_ = [("name", c_char_p), ("function", p), ("flags", c_int),
                ("doc", c_char_p)]


class MemberDef(Structure):
    _fields_ = [("name", c_char_p), ("type", c_int), ("offset", c_ssize_t),
                ("flags", c_int), ("doc", c_char_p)]


class GetSetDef(Structure):
    _fields_ = [("name", c_char_p), ("get", p), ("set", p), ("doc", c_char_p),
                ("closure", p)]


def api(name, result, *args):
    f = pythonapi[name]
    f.restype = result
    f.argtypes = args
    return f


def attempt(f, *args, **kw):
    try:
        print("  ->", f(*args, **kw))
    except Exception as e:
        print("  ", type(e).__name__, e)


from_spec = api("PyType_FromSpec", o, POINTER(Spec))
from_bases = api("PyType_FromSpecWithBases", o, POINTER(Spec), o)
from_module = api("PyType_FromModuleAndSpec", o, o, POINTER(Spec), o)
NULL = o()
kept = []


def address(v):
    return cast(v, p).value


def table(kind, rows):
    out = (kind * (len(rows) + 1))(*[kind(*row) for row in rows])
    kept.append((out, rows))
    return address(out)


def spec(name, basicsize=0, flags=BASETYPE, itemsize=0, slots=(), **named):
    rows = [*slots]
    for slot, value in named.items():
        kept.append(value)
        rows.append((SLOTS[slot], value if value is None
                     or isinstance(value, int) else address(value)))
    s = Spec(name.encode() if name else None, basicsize, itemsize, flags,
             cast(table(Slot, rows), POINTER(Slot)))
    kept.append(s)
    return s


def show(cls):
    print(cls, cls.__name__, cls.__qualname__, cls.__module__, cls.__bases__,
          cls.__basicsize__, cls.__itemsize__, hex(cls.__flags__))
    print("  ", re.sub(" at 0x[0-9a-f]+", "", str({**vars(cls)})))


def text(s):
    return c_char_p(s.encode())


def value_at(address_or_null):
    """The object at an address that C code passed, or its absence."""
    return cast(address_or_null, o).value if address_or_null else "absent"
