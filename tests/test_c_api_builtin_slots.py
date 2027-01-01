"""What C code finds in the slots of built-in types and Python classes."""
import ctypes
import types
from ctypes import (PYFUNCTYPE, c_int, c_ssize_t, c_void_p, py_object,
                    pythonapi)

# The numbers of typeslots.h, from 1 on
SLOTS = """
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
    tp_finalize am_send""".split()

get_slot = pythonapi.PyType_GetSlot
get_slot.argtypes = [py_object, c_int]
get_slot.restype = c_void_p


def slot(tp, name):
    return get_slot(tp, SLOTS.index(name) + 1)


O = py_object
UNARY = PYFUNCTYPE(O, O)
BINARY = PYFUNCTYPE(O, O, O)
TERNARY = PYFUNCTYPE(O, O, O, O)
COMPARE = PYFUNCTYPE(O, O, O, c_int)
SIZE = PYFUNCTYPE(c_ssize_t, O)
ASK = PYFUNCTYPE(c_int, O)
CONTAINS = PYFUNCTYPE(c_int, O, O)
SET = PYFUNCTYPE(c_int, O, O, O)
ITEM = PYFUNCTYPE(O, O, c_ssize_t)
SET_ITEM = PYFUNCTYPE(c_int, O, c_ssize_t, O)
VISIT = PYFUNCTYPE(c_int, c_void_p, c_void_p)
TRAVERSE = PYFUNCTYPE(c_int, O, VISIT, c_void_p)


def call(kind, tp, name, *args):
    try:
        return kind(slot(tp, name))(*args)
    except Exception as e:
        return f"{type(e).__name__}: {e}"


class List(list):
    def __init__(self, *args):
        print("  List.__init__", args)

    def __len__(self):
        return 42

    def __repr__(self):
        return "a List"


class Plain:
    def __add__(self, other):
        return "sum", other

    def __iter__(self):
        return iter("xy")

    def __call__(self, *args, **keywords):
        return args, keywords


print("unary")
print(call(UNARY, int, "nb_negative", 5), call(UNARY, int, "nb_float", 5))
print(call(UNARY, int, "nb_negative", 1 << 80))
print(call(UNARY, float, "tp_repr", 2.5), call(UNARY, str, "tp_repr", "a"))
print(call(UNARY, list, "tp_repr", [1, "b"]), call(UNARY, list, "tp_str", [2]))
print(call(UNARY, list, "tp_repr", List()), call(UNARY, List, "tp_repr", List()))
print(list(call(UNARY, bytes, "tp_iter", b"ab")))

print("binary")
print(call(BINARY, int, "nb_add", 5, 6), call(BINARY, int, "nb_add", 5, "6"))
print(call(BINARY, int, "nb_true_divide", 1, 0))
print(call(BINARY, list, "sq_concat", [1], [2]))
print(call(BINARY, list, "sq_concat", [1], (2,)))
print(call(BINARY, list, "mp_subscript", [1, 2, 3], slice(1, None)))
print(call(BINARY, dict, "mp_subscript", {1: 2}, 3))
print(call(BINARY, object, "tp_getattro", 5, "imag"))
print(call(BINARY, object, "tp_getattro", 5, "nothing"))
print(call(BINARY, Plain, "nb_add", Plain(), 7))
print(call(TERNARY, int, "nb_power", 3, 4, 5))
print(call(TERNARY, int, "nb_power", 3, 4, None))
print(call(TERNARY, types.FunctionType, "tp_descr_get", call, 5, int).__self__)

print("other results")
print(call(COMPARE, int, "tp_richcompare", 5, 6, 0),
      call(COMPARE, int, "tp_richcompare", 5, 6, 4),
      call(COMPARE, int, "tp_richcompare", 5, "6", 2))
print(call(SIZE, str, "tp_hash", "abc") == hash("abc"),
      call(SIZE, int, "tp_hash", -1), call(SIZE, list, "tp_hash", []))
print(call(SIZE, list, "sq_length", List()), call(SIZE, List, "sq_length",
                                                  List()))
print(call(SIZE, dict, "mp_length", {1: 2}))
print(call(ASK, int, "nb_bool", 0), call(ASK, float, "nb_bool", 0.5))
print(call(CONTAINS, list, "sq_contains", [1, 2], 2),
      call(CONTAINS, dict, "sq_contains", {1: 2}, 2),
      call(CONTAINS, dict, "sq_contains", {1: 2}, []))
print(call(ITEM, list, "sq_item", [5, 6], 1),
      call(ITEM, list, "sq_item", [5, 6], 2),
      call(ITEM, str, "sq_item", "ab", 1),
      call(ITEM, tuple, "sq_repeat", (1,), 3))

print("changes")
items = [1, 2, 3]
print(call(SET_ITEM, list, "sq_ass_item", items, 1, "new"),
      call(SET_ITEM, list, "sq_ass_item", items, 9, "new"), items)
print(call(SET, list, "mp_ass_subscript", items, slice(0, 2), "xyz"), items)
table = {}
print(call(SET, dict, "mp_ass_subscript", table, "k", "v"), table)
plain = Plain()
print(call(SET, object, "tp_setattro", plain, "name", 1), vars(plain),
      call(SET, object, "tp_setattro", 5, "name", 1))
print(call(BINARY, list, "sq_inplace_concat", items, "+"), items)

print("calls")
INIT = PYFUNCTYPE(c_int, O, O, O)
made = call(TERNARY, list, "tp_new", List, (), {})
print(type(made), call(INIT, list, "tp_init", made, ("ab",), {}), list(made))
print(call(INIT, List, "tp_init", made, ("cd",), {}), list(made))
print(call(INIT, object, "tp_init", made, (), {}), list(made))
print(call(INIT, list, "tp_init", made, (1,), {}))
print(call(INIT, list, "tp_init", made, (), {"x": 1}))
print(call(TERNARY, int, "tp_new", int, ("ff",), {"base": 16}))
print(call(TERNARY, object, "tp_new", int, (), {}))
print(call(TERNARY, type, "tp_new", type, ("New", (int,), {"a": 1}), {}).a)
print(call(TERNARY, Plain, "tp_call", plain, (1, 2), {"k": 3}))
print(call(TERNARY, type, "tp_call", dict, (), {"k": 3}))

print("iteration")
NEXT = PYFUNCTYPE(c_void_p, O)
once = iter([list])
following = NEXT(slot(type(once), "tp_iternext"))
print(following(once) == id(list), following(once), following(once))
print(call(UNARY, type(once), "tp_iter", once) is once)

print("references")
kept = [object(), "text", Plain()]
seen = []
visit = VISIT(lambda v, arg: seen.append((v, arg)) or 0)
print(call(TRAVERSE, list, "tp_traverse", kept, visit, 99))
print(sorted(v for v, _ in seen) == sorted(map(id, kept)),
      {arg for _, arg in seen})
stop = VISIT(lambda v, arg: 5)
print(call(TRAVERSE, list, "tp_traverse", kept, stop, None))
print(call(ASK, list, "tp_clear", kept), kept)

print("the same functions")
for name in "PyObject_GenericGetAttr", "PyObject_GenericSetAttr":
    address = ctypes.cast(getattr(pythonapi, name), c_void_p).value
    names = [f"{tp.__name__}.{field}"
             for tp in (object, int, list, dict, type, Plain, List)
             for field in ("tp_getattro", "tp_setattro")
             if slot(tp, field) == address]
    print(name, names)
address = ctypes.cast(pythonapi.PyObject_SelfIter, c_void_p).value
print([slot(tp, "tp_iter") == address
       for tp in (type(iter([])), zip, map, enumerate, list, dict)])
address = ctypes.cast(pythonapi.PyObject_HashNotImplemented, c_void_p).value
print([slot(tp, "tp_hash") == address for tp in (list, dict, set, int, List)])
print(slot(bool, "nb_add") == slot(int, "nb_add"),
      slot(int, "nb_add") == slot(float, "nb_add"),
      slot(KeyError, "tp_new") == slot(Exception, "tp_new"),
      slot(List, "sq_concat") == slot(list, "sq_concat"),
      slot(Plain, "tp_hash") == slot(object, "tp_hash"))

print("no such slot")
for number in 0, -1, len(SLOTS) + 1:
    try:
        print(get_slot(int, number))
    except SystemError as e:
        print("SystemError", str(e).rpartition(":")[2].strip())

print("which slots there are")
# Not in the structs of bpython's own types, except for `tp_clear`: there are
# more types with that than in CPython.
HIDDEN = {"bf_getbuffer", "bf_releasebuffer", "am_send", "tp_doc",
          "tp_methods", "tp_members", "tp_getset", "tp_bases", "tp_is_gc",
          "tp_clear"}
for tp in (object, type, int, bool, float, complex, str, bytes, bytearray,
           tuple, list, dict, set, frozenset, slice, range, memoryview,
           property, staticmethod, classmethod, enumerate, zip, map, filter,
           reversed, super, BaseException, KeyError, OSError, StopIteration,
           type(None), type(...), type(NotImplemented), type(iter([])),
           type(iter({})), type({}.keys()), type({}.items()),
           types.FunctionType, types.BuiltinFunctionType, types.MethodType,
           types.ModuleType, types.GeneratorType, types.CoroutineType,
           types.CodeType, types.CellType, types.MappingProxyType,
           types.GenericAlias, types.UnionType, types.SimpleNamespace,
           Plain, List):
    print(tp.__name__, *[name for name in SLOTS
                         if name not in HIDDEN and slot(tp, name)])
