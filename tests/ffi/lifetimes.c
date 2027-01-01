/* An extension for the start and the end of objects, types and modules.
 * tests/test_c_api_lifetimes.py compiles it. */
#include <Python.h>
#include <stddef.h>

/* ---- a field that nothing but tp_alloc sets ------------------------------ */

typedef struct {
    PyObject_HEAD
    PyObject *item;
    long numbers[4];
} Raw;

static void raw_dealloc(PyObject *self) {
    Py_XDECREF(((Raw *)self)->item);
    Py_TYPE(self)->tp_free(self);
}

static PyObject *raw_is_clear(PyObject *self, PyObject *ignored) {
    (void)ignored;
    const Raw *raw = (Raw *)self;
    int clear = raw->item == NULL;
    for (int i = 0; i < 4; i++) { clear = clear && raw->numbers[i] == 0; }
    return Py_NewRef(clear ? Py_True : Py_False);
}

static PyObject *raw_fill(PyObject *self, PyObject *item) {
    Raw *raw = (Raw *)self;
    Py_XSETREF(raw->item, Py_NewRef(item));
    for (int i = 0; i < 4; i++) { raw->numbers[i] = -1; }
    Py_RETURN_NONE;
}

static PyMethodDef raw_methods[] = {
    { "is_clear", raw_is_clear, METH_NOARGS, NULL },
    { "fill", raw_fill, METH_O, NULL },
    { NULL, NULL, 0, NULL },
};

#define HEAD PyVarObject_HEAD_INIT(NULL, 0)
#define BASE (Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE)

static PyTypeObject Raw_Type = {
    HEAD.tp_name = "lifetimes.Raw",
    .tp_basicsize = sizeof(Raw),
    .tp_flags = BASE,
    .tp_new = PyType_GenericNew,
    .tp_dealloc = raw_dealloc,
    .tp_methods = raw_methods,
};

/* ---- a finalizer that keeps the object ----------------------------------- */

typedef struct {
    PyObject_HEAD
    PyObject *weakrefs;
    PyObject *keep_in;    /* a list, or NULL */
} Phoenix;

static int phoenix_init(PyObject *self, PyObject *args, PyObject *keywords) {
    (void)keywords;
    if (PyTuple_GET_SIZE(args) == 1) {
        ((Phoenix *)self)->keep_in = Py_NewRef(PyTuple_GET_ITEM(args, 0));
    }
    return 0;
}

static void phoenix_finalize(PyObject *self) {
    PyObject *list = ((Phoenix *)self)->keep_in;
    if (list != NULL) { (void)PyList_Append(list, self); }
}

static void phoenix_dealloc(PyObject *self) {
    Phoenix *phoenix = (Phoenix *)self;
    if (PyObject_CallFinalizerFromDealloc(self) < 0) { return; }
    if (phoenix->weakrefs != NULL) { PyObject_ClearWeakRefs(self); }
    Py_CLEAR(phoenix->keep_in);
    Py_TYPE(self)->tp_free(self);
}

static PyTypeObject Phoenix_Type = {
    HEAD.tp_name = "lifetimes.Phoenix",
    .tp_basicsize = sizeof(Phoenix),
    .tp_flags = BASE,
    .tp_new = PyType_GenericNew,
    .tp_init = phoenix_init,
    .tp_finalize = phoenix_finalize,
    .tp_dealloc = phoenix_dealloc,
    .tp_weaklistoffset = offsetof(Phoenix, weakrefs),
};

/* ---- two static bases ---------------------------------------------------- */

static PyObject *first_repr(PyObject *self) {
    (void)self;
    return PyUnicode_FromString("repr of First");
}

static PyObject *second_str(PyObject *self) {
    (void)self;
    return PyUnicode_FromString("str of Second");
}

static PyObject *second_method(PyObject *self, PyObject *ignored) {
    (void)self;
    (void)ignored;
    return PyUnicode_FromString("method of Second");
}

static PyMethodDef second_methods[] = {
    { "method", second_method, METH_NOARGS, NULL },
    { NULL, NULL, 0, NULL },
};

static PyTypeObject First_Type = {
    HEAD.tp_name = "lifetimes.First",
    .tp_basicsize = sizeof(PyObject),
    .tp_flags = BASE,
    .tp_repr = first_repr,
};

static PyTypeObject Second_Type = {
    HEAD.tp_name = "lifetimes.Second",
    .tp_basicsize = sizeof(PyObject),
    .tp_flags = BASE,
    .tp_str = second_str,
    .tp_methods = second_methods,
};

static PyTypeObject Both_Type = {
    HEAD.tp_name = "lifetimes.Both",
    .tp_base = &First_Type,
    .tp_flags = BASE,
    .tp_new = PyType_GenericNew,
};

static int ready_both(void) {
    if (PyType_Ready(&First_Type) < 0 || PyType_Ready(&Second_Type) < 0) {
        return -1;
    }
    if (Both_Type.tp_bases == NULL) {
        PyObject *bases = PyTuple_New(2);
        if (bases == NULL) { return -1; }
        PyTuple_SET_ITEM(bases, 0, Py_NewRef((PyObject *)&First_Type));
        PyTuple_SET_ITEM(bases, 1, Py_NewRef((PyObject *)&Second_Type));
        Both_Type.tp_bases = bases;
    }
    return PyType_Ready(&Both_Type);
}

/* ---- a module with a type in its state ----------------------------------- */

typedef struct {
    PyObject *type;
} State;

static int frees;

static PyObject *count_frees(PyObject *module, PyObject *ignored) {
    (void)module;
    (void)ignored;
    return PyLong_FromLong(frees);
}

static PyType_Slot own_slots[] = { { 0, NULL } };

static PyType_Spec own_spec = {
    .name = "lifetimes.Own",
    .basicsize = sizeof(PyObject),
    .flags = Py_TPFLAGS_DEFAULT,
    .slots = own_slots,
};

static int add_static(PyObject *module, PyTypeObject *type) {
    const char *name = strrchr(type->tp_name, '.') + 1;
    return PyModule_AddObjectRef(module, name, (PyObject *)type);
}

static int module_exec(PyObject *module) {
    State *state = PyModule_GetState(module);
    state->type = PyType_FromModuleAndSpec(module, &own_spec, NULL);
    if (state->type == NULL
        || PyModule_AddObjectRef(module, "Own", state->type) < 0) {
        return -1;
    }
    if (PyType_Ready(&Raw_Type) < 0 || PyType_Ready(&Phoenix_Type) < 0
        || ready_both() < 0) {
        return -1;
    }
    PyObject *text = PyUnicode_FromString("from the dict");
    if (text == NULL) { return -1; }
    int bad = PyDict_SetItemString(Raw_Type.tp_dict, "noted", text);
    Py_DECREF(text);
    if (bad) { return -1; }
    return add_static(module, &Raw_Type) < 0
        || add_static(module, &Phoenix_Type) < 0
        || add_static(module, &Both_Type) < 0 ? -1 : 0;
}

static int module_traverse(PyObject *module, visitproc visit, void *arg) {
    Py_VISIT(((State *)PyModule_GetState(module))->type);
    return 0;
}

static int module_clear(PyObject *module) {
    Py_CLEAR(((State *)PyModule_GetState(module))->type);
    return 0;
}

static void module_free(void *module) {
    frees++;
    (void)module_clear(module);
}

static PyMethodDef methods[] = {
    { "count_frees", count_frees, METH_NOARGS, NULL },
    { NULL, NULL, 0, NULL },
};

static PyModuleDef_Slot slots[] = {
    { Py_mod_exec, (void *)module_exec },
    { Py_mod_multiple_interpreters, Py_MOD_PER_INTERPRETER_GIL_SUPPORTED },
    { 0, NULL },
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    .m_name = "lifetimes",
    .m_size = sizeof(State),
    .m_methods = methods,
    .m_slots = slots,
    .m_traverse = module_traverse,
    .m_clear = module_clear,
    .m_free = module_free,
};

PyMODINIT_FUNC PyInit_lifetimes(void) { return PyModuleDef_Init(&module); }
