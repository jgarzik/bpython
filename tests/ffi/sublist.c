/* An extension with static types over `list`, which call the slots of their
 * bases. tests/test_c_api_compiled.py compiles it. */
#include <Python.h>

typedef struct {
    PyListObject list;
    PyObject *extra;    /* a tuple that only C code has seen */
} Sublist;

static int sub_traverse(PyObject *self, visitproc visit, void *arg) {
    Py_VISIT(((Sublist *)self)->extra);
    return PyList_Type.tp_traverse(self, visit, arg);
}

static int sub_clear(PyObject *self) {
    Py_CLEAR(((Sublist *)self)->extra);
    return PyList_Type.tp_clear(self);
}

static void sub_dealloc(PyObject *self) {
    PyObject_GC_UnTrack(self);
    Py_CLEAR(((Sublist *)self)->extra);
    PyList_Type.tp_dealloc(self);
}

/* Keeps itself and the arguments, so each instance is in a cycle. */
static int sub_init(PyObject *self, PyObject *args, PyObject *keywords) {
    if (PyList_Type.tp_init(self, args, keywords) < 0) { return -1; }
    PyObject *extra = PyTuple_New(2);
    if (extra == NULL) { return -1; }
    PyTuple_SET_ITEM(extra, 0, Py_NewRef(self));
    PyTuple_SET_ITEM(extra, 1, Py_NewRef(args));
    Py_XSETREF(((Sublist *)self)->extra, extra);
    return 0;
}

static PyObject *sub_repr(PyObject *self) { return PyList_Type.tp_repr(self); }

static PyObject *sub_extra(PyObject *self, void *closure) {
    (void)closure;
    return Py_NewRef(((Sublist *)self)->extra);
}

static PyGetSetDef sub_getset[] = {
    { "extra", sub_extra, NULL, NULL, NULL },
    { NULL, NULL, NULL, NULL, NULL },
};

static PyTypeObject Sublist_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "sublist.Sublist",
    .tp_doc = "Sublist(items)\n--\n\nA list with more.",
    .tp_basicsize = sizeof(Sublist),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE | Py_TPFLAGS_HAVE_GC,
    .tp_traverse = sub_traverse,
    .tp_clear = sub_clear,
    .tp_dealloc = sub_dealloc,
    .tp_init = sub_init,
    .tp_repr = sub_repr,
    .tp_getset = sub_getset,
};

static int ends;

static void second_dealloc(PyObject *self) {
    ends++;
    Sublist_Type.tp_dealloc(self);
}

/* Its base is not ready when this type gets ready. */
static PyTypeObject Second_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "sublist.Second",
    .tp_base = &Sublist_Type,
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_dealloc = second_dealloc,
};

static PyObject *count_ends(PyObject *self, PyObject *args) {
    (void)self;
    (void)args;
    return PyLong_FromLong(ends);
}

static PyObject *half;

/* Begins a tuple, which finish() completes. */
static PyObject *begin(PyObject *self, PyObject *item) {
    (void)self;
    half = PyTuple_New(2);
    if (half == NULL) { return NULL; }
    PyTuple_SET_ITEM(half, 0, Py_NewRef(item));
    Py_RETURN_NONE;
}

static PyObject *finish(PyObject *self, PyObject *item) {
    (void)self;
    PyObject *done = half;
    half = NULL;
    PyTuple_SET_ITEM(done, 1, Py_NewRef(item));
    return done;
}

static PyMethodDef methods[] = {
    { "count_ends", count_ends, METH_NOARGS, NULL },
    { "begin", begin, METH_O, NULL },
    { "finish", finish, METH_O, NULL },
    { NULL, NULL, 0, NULL },
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    .m_name = "sublist",
    .m_size = -1,
    .m_methods = methods,
};

PyMODINIT_FUNC PyInit_sublist(void) {
    Sublist_Type.tp_base = &PyList_Type;
    if (PyType_Ready(&Second_Type) < 0 || PyType_Ready(&Sublist_Type) < 0) {
        return NULL;
    }
    PyObject *m = PyModule_Create(&module);
    if (m == NULL) { return NULL; }
    if (PyModule_AddObjectRef(m, "Sublist", (PyObject *)&Sublist_Type) < 0
        || PyModule_AddObjectRef(m, "Second", (PyObject *)&Second_Type) < 0) {
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
