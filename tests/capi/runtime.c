#include <errno.h>

typedef struct _object PyObject;
extern void PyErr_SetString(PyObject *, const char *);
extern void PyErr_WriteUnraisable(PyObject *);
extern void PyErr_Print(void);
extern void _PyErr_BadInternalCall(const char *, int);
extern PyObject *PyErr_SetFromErrno(PyObject *);

void report(PyObject *type, PyObject *obj) {
    PyErr_SetString(type, "first");
    PyErr_WriteUnraisable(obj);
    PyErr_SetString(type, "second");
    PyErr_Print();
}

void bad(void) {
    _PyErr_BadInternalCall("source.c", 12);
}

void missing(PyObject *type) {
    errno = ENOENT;
    PyErr_SetFromErrno(type);
}
