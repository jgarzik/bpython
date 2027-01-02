"""The generated parts of the C API, for tools/gen.py.

A Blood function becomes an API function by an annotation that states its C
signature in terms of what the interpreter makes of it:

    // @capi int PyList_Append(object, object)

    object    a Val: borrowed as an argument, a new reference as a result
    borrowed  as a result: a Val that something else keeps alive
    stolen    as an argument: a Val whose reference the function takes over
    int, ssize, long     an i64
    size, pointer        a u64
    text      as an argument: a UTF-8 C string as a str
    ucs4      a u32 code point
    double    an f64
    void      no result
    bool      as a result: an int from a bool

A function that fails returns NULL, -1 or -1.0 to C. A name that starts with
`_PyBp_` is for the shims alone.

C code finds a C function in each slot of a built-in type or a Python class. It
is in capi_slots_shim.c and runs the native function that the interpreter has
in the slot. src/ffi/capi_slots.h has a macro for each class of slots.

C files named src/ffi/capi_*.c define the functions that need no interpreter
or have variable arguments; `capi_PyX` is `PyX` for extensions.
"""

import re

SIGNATURE = re.compile(r"^(\w+) (\w+)\(([\w, ]*)\)$")
C_FUNCTION = re.compile(
    r"^((?:const )?(?:struct )?\w+ (?:\*(?:const )?)*)"
    r"capi_(_?Py\w+)\(([^;{]*)\) \{", re.M)

# kind -> (C type, how C makes a word of `x`, how Blood reads the word at `x`)
ARGS = {
    "object": ("PyObject *", "WORD({})", "c_val(w, mut t, ct_load_ptr({}))"),
    "stolen": ("PyObject *", "WORD({})", "c_take(w, mut t, ct_load_ptr({}))"),
    "int": ("int", "(uint64_t)(int64_t){}", "ct_load_ptr({}).to_i64()"),
    "ssize": ("Py_ssize_t", "(uint64_t){}", "ct_load_ptr({}).to_i64()"),
    "long": ("int64_t", "(uint64_t){}", "ct_load_ptr({}).to_i64()"),
    "ucs4": ("uint32_t", "{}", "ct_load_ptr({}).to_u32()"),
    "uint": ("unsigned int", "(uint64_t){}", "ct_load_ptr({})"),
    "size": ("uint64_t", "{}", "ct_load_ptr({})"),
    "pointer": ("const void *", "WORD({})", "ct_load_ptr({})"),
    "text": ("const char *", "WORD({})", "c_text(ct_load_ptr({}))"),
    "double": ("double", "capi_bits({})",
               "std.f64.from_bits(ct_load_ptr({}))"),
}

# kind -> (C type, how C makes the result of a word, how Blood makes a word of
# the value `{}`, the word after an error)
MINUS_ONE = "0xFFFF_FFFF_FFFF_FFFF"
RESULTS = {
    "object": ("PyObject *", "OBJECT({})", "c_new(w, mut t, {})", "0"),
    "borrowed": ("PyObject *", "OBJECT({})", "c_borrow(w, mut t, {})", "0"),
    "int": ("int", "(int){}", "{}.to_u64()", MINUS_ONE),
    "bool": ("int", "(int){}", "if {} {{ 1 }} else {{ 0 }}", MINUS_ONE),
    "ssize": ("Py_ssize_t", "(Py_ssize_t){}", "{}.to_u64()", MINUS_ONE),
    "long": ("int64_t", "(int64_t){}", "{}.to_u64()", MINUS_ONE),
    "size": ("uint64_t", "{}", "{}", MINUS_ONE),
    "pointer": ("void *", "OBJECT({})", "{}", "0"),
    "double": ("double", "capi_double({})", "{}.to_bits()",
               "0xBFF0_0000_0000_0000"),
    "void": ("void", None, None, "0"),
}

# The fields of a PyHeapTypeObject from byte 24 on, each eight bytes long.
TYPE_FIELDS = """
    tp_name tp_basicsize tp_itemsize tp_dealloc tp_vectorcall_offset
    tp_getattr tp_setattr tp_as_async tp_repr tp_as_number tp_as_sequence
    tp_as_mapping tp_hash tp_call tp_str tp_getattro tp_setattro tp_as_buffer
    tp_flags tp_doc tp_traverse tp_clear tp_richcompare tp_weaklistoffset
    tp_iter tp_iternext tp_methods tp_members tp_getset tp_base tp_dict
    tp_descr_get tp_descr_set tp_dictoffset tp_init tp_alloc tp_new tp_free
    tp_is_gc tp_bases tp_mro tp_cache tp_subclasses tp_weaklist tp_del
    tp_version_tag tp_finalize tp_vectorcall tp_watched
    am_await am_aiter am_anext am_send
    nb_add nb_subtract nb_multiply nb_remainder nb_divmod nb_power nb_negative
    nb_positive nb_absolute nb_bool nb_invert nb_lshift nb_rshift nb_and nb_xor
    nb_or nb_int nb_reserved nb_float nb_inplace_add nb_inplace_subtract
    nb_inplace_multiply nb_inplace_remainder nb_inplace_power
    nb_inplace_lshift nb_inplace_rshift nb_inplace_and nb_inplace_xor
    nb_inplace_or nb_floor_divide nb_true_divide nb_inplace_floor_divide
    nb_inplace_true_divide nb_index nb_matrix_multiply
    nb_inplace_matrix_multiply
    mp_length mp_subscript mp_ass_subscript
    sq_length sq_concat sq_repeat sq_item was_sq_slice sq_ass_item
    was_sq_ass_slice sq_contains sq_inplace_concat sq_inplace_repeat
    bf_getbuffer bf_releasebuffer""".split()

# The names behind the numbers of PyType_Slot, from 1 on (typeslots.h).
TYPE_SLOTS = """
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

# These share the word of the slot that takes the name as an object.
TEXT_SLOTS = {"tp_getattr": "tp_getattro", "tp_setattr": "tp_setattro"}

# The classes of natives that C code can call through a slot, in the order of
# their numbers.
SLOT_CLASSES = """unary binary ternary richcmp hash len bool contains setattr
    ssizearg ssizeobjarg call init dealloc clear traverse""".split()

# Natives that extensions know as functions of the API. If several stand for
# one function, the first is what the function becomes in a slot.
SLOT_FUNCTIONS = {
    "N_GENERIC_GETATTR": "PyObject_GenericGetAttr",
    "N_GENERIC_SETATTR": "PyObject_GenericSetAttr",
    "N_HASH_NOT_IMPLEMENTED": "PyObject_HashNotImplemented",
    "N_IT_SELF": "PyObject_SelfIter",
    "N_SEQITER_SELF": "PyObject_SelfIter",
    "N_BLTIN_ITER_SELF": "PyObject_SelfIter",
    "N_BYTES_ITER_SELF": "PyObject_SelfIter",
    "N_STR_ITER_SELF": "PyObject_SelfIter",
    "N_STRFMT_ITER_SELF": "PyObject_SelfIter",
    "N_DEQUEITER_SELF": "PyObject_SelfIter",
}

# Set in the number of a call that is for a slot. The class of the slot is
# behind it, and the number of the native in the lower half.
SLOT_CALL = 1 << 31

C_HEADER = "/* Generated by tools/gen.py. Do not edit. */\n"


class Function:
    """One API function that a Blood function serves."""

    def __init__(self, signature, fn, effects, die):
        m = SIGNATURE.match(signature)
        if not m:
            die(f"{fn}: cannot read @capi {signature}")
        self.result, self.name, args = m.groups()
        self.args = [a for a in args.split(", ") if a]
        self.fn = fn
        self.has_fails = "fails" in effects
        self.thread = "thread" in effects
        if self.result not in RESULTS:
            die(f"{fn}: unknown C API result {self.result}")
        for a in self.args:
            if a not in ARGS:
                die(f"{fn}: unknown C API argument {a}")

    def prototype(self):
        params = ", ".join(joined(ARGS[a][0], f"a{i}")
                           for i, a in enumerate(self.args))
        return joined(RESULTS[self.result][0],
                      f"capi_{self.name}({params or 'void'})")

    def stub(self, number):
        words = ", ".join(ARGS[a][1].format(f"a{i}")
                          for i, a in enumerate(self.args))
        call = f"capi_call({number}, args)"
        make = RESULTS[self.result][1]
        last = f"return {make.format(call)};" if make else f"(void){call};"
        return (f"{self.prototype()} {{\n"
                f"    const uint64_t args[] = {{ {words or '0'} }};\n"
                f"    {last}\n}}\n")

    def arm(self, number):
        out = [f"        {number} => {{"]
        for i, a in enumerate(self.args):
            at = f"args + {i * 8}" if i else "args"
            out.append(f"            let a{i} = {ARGS[a][2].format(at)}")
        args = ["w", "mut t"] if self.thread else []
        args.extend(f"a{i}" for i in range(len(self.args)))
        call = f"{self.fn}({', '.join(args)})"
        convert, failure = RESULTS[self.result][2:]
        lines = []
        if convert is None:
            lines = [call + "?" * self.has_fails, "0"]
        else:
            lines = [f"let r = {call}{'?' * self.has_fails}",
                     convert.format("r")]
        if self.has_fails:
            out.append("            try {")
            out += [f"                {line}" for line in lines]
            out.append("            } catch { PyErr { .. } => "
                       f"{failure} }}")
        else:
            out += [f"            {line}" for line in lines]
        out.append("        },")
        return "\n".join(out)


def joined(c_type, name):
    return c_type + name if c_type.endswith("*") else f"{c_type} {name}"


def c_functions(ffi):
    """The (name, prototype) pairs of the functions written in C."""
    found = []
    for path in sorted(ffi.glob("capi_*.c")):
        if path.name in ("capi_stubs_shim.c", "capi_slots_shim.c"):
            continue
        for m in C_FUNCTION.finditer(path.read_text()):
            result, name, params = m.groups()
            params = re.sub(r"\s+", " ", params)
            found.append((name, f"{result}capi_{name}({params})"))
    return found


def header(functions, written):
    out = [C_HEADER]
    out += [f"{f.prototype()};" for f in functions]
    out += [f"{prototype};" for _, prototype in written]
    return "\n".join(out) + "\n"


def stubs(functions, written):
    out = [C_HEADER, '#include "capi.h"', '#include "capi_symbols.h"', "",
           "#include <string.h>", "",
           "#define WORD(p) ((uint64_t)(uintptr_t)(p))",
           "#define OBJECT(word) ((void *)(uintptr_t)(word))", ""]
    if any("double" in f.args for f in functions):
        out += ["static inline uint64_t capi_bits(double v) {",
                "    uint64_t bits;", "    memcpy(&bits, &v, sizeof(bits));",
                "    return bits;", "}", ""]
    if any(f.result == "double" for f in functions):
        out += ["static inline double capi_double(uint64_t bits) {",
                "    double v;", "    memcpy(&v, &bits, sizeof(v));",
                "    return v;", "}", ""]
    out += [f.stub(i) for i, f in enumerate(functions)]
    names = [f.name for f in functions] + [name for name, _ in written]
    out.append("const struct capi_symbol capi_function_symbols[] = {")
    out += [f'    {{ "{name}", WORD(capi_{name}), 0 }},'
            for name in sorted(names) if not name.startswith("_PyBp_")]
    out += ["    { NULL, 0, 0 },", "};"]
    return "\n".join(out) + "\n"


def read_data(path):
    rows = []
    for line in path.read_text().splitlines():
        words = line.split("#")[0].split(maxsplit=2)
        if words:
            rows.append(words)
    return rows


def type_slot_table(slots):
    """The slot word and the struct offset for each number of a PyType_Slot."""
    out = [
        "/// For each number of a `PyType_Slot` the word of a type object,"
        + " or 0 if",
        "/// there is none, and the offset in a `PyHeapTypeObject`.",
        f"pub const C_TYPE_SLOTS: [u64; {2 * len(TYPE_SLOTS) + 2}] = [",
        "    0, 0,",
    ]
    for name in TYPE_SLOTS:
        word = slots.get(TEXT_SLOTS.get(name, name), ("0",))[0]
        out.append(f"    {word}, {24 + 8 * TYPE_FIELDS.index(name)},")
    return "\n".join(out + ["]\n"])


def slot_functions(natives, die):
    """The C functions for natives in slots, and a table of their addresses."""
    names = {const for _, _, const in natives}
    for const in SLOT_FUNCTIONS.keys() - names:
        die(f"gen_capi.py: {const} is in no slot")
    out = [C_HEADER, '#include "capi_slots.h"', ""]
    rows = []
    firsts = {}
    for const, function in SLOT_FUNCTIONS.items():
        firsts.setdefault(function, const)
    for number, cls, const in natives:
        if const in SLOT_FUNCTIONS:
            rows.append(f"    [{number}] = WORD(capi_{SLOT_FUNCTIONS[const]}),")
            continue
        call = SLOT_CALL | SLOT_CLASSES.index(cls) << 16 | number
        out.append(f"{cls.upper()}({call:#x})")
        rows.append(f"    [{number}] = WORD(s{call:#x}),")
    out += ["", "const uint64_t capi_slot_functions[] = {", *rows, "};", "",
            "const size_t capi_slot_count =",
            "    sizeof(capi_slot_functions) / sizeof(*capi_slot_functions);",
            "", "const struct capi_slot_name capi_slot_names[] = {"]
    numbers = {const: number for number, _, const in natives}
    out += [f"    {{ WORD(capi_{function}), {numbers[const]} }},"
            for function, const in firsts.items()]
    return "\n".join(out + ["    { 0, 0 },", "};"]) + "\n"


def slot_classes():
    out = ["// The classes of slots, as C code numbers them in a call",
           f"pub const C_SLOT_CALL: u64 = 1 << {SLOT_CALL.bit_length() - 1}"]
    out += [f"pub const SLOTC_{cls.upper()}: u64 = {i}"
            for i, cls in enumerate(SLOT_CLASSES)]
    return "\n".join(out) + "\n"


def blood(functions, data, slots, blood_header):
    out = [blood_header, type_slot_table(slots), slot_classes()]
    out.append("/// Runs API function `id`, whose arguments lie at `args`, and "
               "returns the\n/// word that C makes its result from.")
    out.append("pub fn capi_dispatch(w: World, mut t: Thread, id: u64, "
               "args: u64) -> u64\n    needs { Sys } {\n    match id {")
    out += [f.arm(i) for i, f in enumerate(functions)]
    out.append('        _ => {\n            fatal("unknown C API function $id")'
               "\n            0\n        },\n    }\n}\n")
    out.append("/// Offers the objects that extension modules link to.")
    out.append("pub fn capi_add_data(w: World, mut t: Thread) -> bool\n"
               "    needs { Sys } {")
    for name, kind, address in data:
        if kind == "int":
            out.append(f'    if !capi_add_int("{name}",\n'
                       f"        {address.strip()}) {{ return false }}")
            continue
        by_pointer = {"object": "false", "pointer": "true"}[kind]
        out.append(f'    if !capi_add_object(w, mut t, "{name}", {address},\n'
                   f"        {by_pointer}) {{ return false }}")
    out.append("    true\n}")
    return "\n".join(out) + "\n"


def render(entries, slots, natives, root, blood_header, die):
    """The generated files as (path, text) pairs."""
    ffi = root / "src/ffi"
    functions = sorted((Function(sig, fn, effects, die)
                        for sig, fn, effects in entries), key=lambda f: f.name)
    written = c_functions(ffi)
    names = [f.name for f in functions] + [name for name, _ in written]
    for name in set(names):
        if names.count(name) > 1:
            die(f"two definitions of the C API function {name}")
    data = read_data(root / "tools/capi_data.txt")
    return [
        (root / "src/gen/capi.blood",
         blood(functions, data, slots, blood_header)),
        (ffi / "capi_functions.h", header(functions, written)),
        (ffi / "capi_stubs_shim.c", stubs(functions, written)),
        (ffi / "capi_slots_shim.c", slot_functions(natives, die)),
    ]
