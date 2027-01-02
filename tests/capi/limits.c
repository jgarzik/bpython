/* C integer limits for the isolated CPython sqlite3 tests. */
#include <Python.h>
#include <limits.h>

static struct PyModuleDef limits_module = {
    PyModuleDef_HEAD_INIT,
    .m_name = "_testcapi",
    .m_doc = "Integer limits used by the sqlite3 boundary tests.",
    .m_size = 0,
};

PyMODINIT_FUNC
PyInit__testcapi(void)
{
    PyObject *mod = PyModule_Create(&limits_module);
    if (mod == NULL) {
        return NULL;
    }
    if (PyModule_AddIntConstant(mod, "INT_MAX", INT_MAX) < 0) {
        Py_DECREF(mod);
        return NULL;
    }
    PyObject *max = PyLong_FromUnsignedLongLong(ULLONG_MAX);
    if (max == NULL || PyModule_AddObject(mod, "ULLONG_MAX", max) < 0) {
        Py_XDECREF(max);
        Py_DECREF(mod);
        return NULL;
    }
    return mod;
}
