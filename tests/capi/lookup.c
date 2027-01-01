#include <stddef.h>

typedef struct _object PyObject;
typedef struct {
    const char *name;
    PyObject *(*call)(PyObject *, PyObject *);
    int flags;
    const char *doc;
} Method;

extern PyObject *PyCMethod_New(Method *, PyObject *, PyObject *, PyObject *);
extern PyObject *PyObject_CallMethod(PyObject *, const char *,
    const char *, ...);
extern PyObject *PyObject_CallMethodObjArgs(PyObject *, PyObject *, ...);
extern void Py_IncRef(PyObject *);

static PyObject *echo(PyObject *self, PyObject *arg) {
    (void)self;
    Py_IncRef(arg);
    return arg;
}

PyObject *make_method(PyObject *self, PyObject *module, int mode) {
    static Method def = {"echo", echo, 8, "Return the argument."};
    return PyCMethod_New(&def, self, module, mode ? self : NULL);
}

PyObject *call_method(PyObject *s) {
    return PyObject_CallMethod(s, "replace", "ss", "a", "xy");
}

PyObject *call_named(PyObject *s, PyObject *name, PyObject *v) {
    return PyObject_CallMethodObjArgs(s, name, v, NULL);
}

static PyObject *owner(PyObject *self, PyObject *cls, PyObject **args,
    size_t nargs, PyObject *names) {
    (void)self;
    (void)args;
    (void)nargs;
    (void)names;
    Py_IncRef(cls);
    return cls;
}

PyObject *make_class_method(PyObject *self, PyObject *cls) {
    static Method def = {
        "owner", (PyObject *(*)(PyObject *, PyObject *))(void (*)(void))owner,
        0x282, NULL
    };
    return PyCMethod_New(&def, self, NULL, cls);
}
