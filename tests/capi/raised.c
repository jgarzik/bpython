/* Inspect a pending exception before ctypes propagates it to Python. */
typedef struct _object PyObject;
extern PyObject *PyErr_GetRaisedException(void);
extern void PyErr_SetRaisedException(PyObject *);
extern PyObject *PyErr_Occurred(void);
extern void Py_IncRef(PyObject *);
extern void Py_DecRef(PyObject *);

int roundtrip(PyObject *exc) {
    Py_IncRef(exc);
    PyErr_SetRaisedException(exc);
    PyObject *raised = PyErr_GetRaisedException();
    int ok = raised == exc && !PyErr_Occurred() && !PyErr_GetRaisedException();
    if (raised) Py_DecRef(raised);
    return ok;
}

extern void PyErr_Fetch(PyObject **, PyObject **, PyObject **);
extern void PyErr_Restore(PyObject *, PyObject *, PyObject *);
extern void PyErr_NormalizeException(PyObject **, PyObject **, PyObject **);

PyObject *normalize(PyObject *type, PyObject *value) {
    PyObject *tb = 0;
    Py_IncRef(type);
    Py_IncRef(value);
    PyErr_NormalizeException(&type, &value, &tb);
    PyErr_Restore(type, value, tb);
    PyErr_Fetch(&type, &value, &tb);
    if (type) Py_DecRef(type);
    if (tb) Py_DecRef(tb);
    return value;
}
