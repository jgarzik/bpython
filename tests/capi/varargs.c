/* Exercise actual C variadic calls, including converter function pointers. */
#include <stddef.h>
#include <stdarg.h>

typedef struct _object PyObject;
extern int PyArg_UnpackTuple(PyObject *, const char *, ptrdiff_t, ptrdiff_t,
    ...);
extern int PyArg_ParseTupleAndKeywords(PyObject *, PyObject *, const char *,
    char **, ...);
extern int _PyArg_ParseTupleAndKeywords_SizeT(PyObject *, PyObject *,
    const char *, char **, ...);
extern int _PyArg_VaParseTupleAndKeywords_SizeT(PyObject *, PyObject *,
    const char *, char **, va_list);
extern int _PyArg_ParseTuple_SizeT(PyObject *, const char *, ...);
extern PyObject *Py_BuildValue(const char *, ...);
extern PyObject *_Py_BuildValue_SizeT(const char *, ...);
extern PyObject *PyObject_CallFunctionObjArgs(PyObject *, ...);
extern PyObject *_PyObject_CallMethod_SizeT(PyObject *, const char *,
    const char *, ...);
extern PyObject *_PyObject_CallFunction_SizeT(PyObject *, const char *, ...);

static int convert(PyObject *obj, void *out) {
    *(PyObject **)out = obj;
    return 1;
}

PyObject *parse_kw(PyObject *args, PyObject *kw) {
    static char *names[] = {"text", "x", "truth", "obj", NULL};
    const char *s;
    ptrdiff_t n, x = 10;
    int truth = 0;
    PyObject *obj = NULL;
    if (!_PyArg_ParseTupleAndKeywords_SizeT(args, kw, "s#|n$pO&:f", names,
        &s, &n, &x, &truth, convert, &obj)) return NULL;
    return _Py_BuildValue_SizeT("(y#niO)", s, n, x, truth, obj ? obj : kw);
}

static int parse_v(PyObject *args, PyObject *kw, const char *fmt, ...) {
    static char *names[] = {"a", "b", NULL};
    va_list ap;
    va_start(ap, fmt);
    int ok = _PyArg_VaParseTupleAndKeywords_SizeT(args, kw, fmt, names, ap);
    va_end(ap);
    return ok;
}

PyObject *parse_pair(PyObject *args, PyObject *kw) {
    static char *names[] = {"a", "b", NULL};
    int a;
    double b = 1.5;
    if (!PyArg_ParseTupleAndKeywords(args, kw, "i|d:pair", names, &a, &b))
        return NULL;
    if (!parse_v(args, kw, "i|d:pair", &a, &b)) return NULL;
    return Py_BuildValue("{s:[i,d],s:(s,s)}", "values", a, b, "names",
        "a", "b");
}

PyObject *parse_nested(PyObject *args, PyObject *type) {
    PyObject *item, *v;
    long a, b;
    if (!PyArg_UnpackTuple(args, "nested", 2, 2, &item, &v)) return NULL;
    if (!_PyArg_ParseTuple_SizeT(args, "(ll)O!:nested", &a, &b, type, &v))
        return NULL;
    return Py_BuildValue("llO", a, b, v);
}

PyObject *call_pair(PyObject *fn, PyObject *v) {
    return PyObject_CallFunctionObjArgs(fn, v, v, NULL);
}

PyObject *call_fmt(PyObject *fn) {
    return _PyObject_CallFunction_SizeT(fn, "is#", 3, "a\0b", (ptrdiff_t)3);
}

PyObject *call_method(PyObject *v) {
    return _PyObject_CallMethod_SizeT(v, "replace", "ss", "X", "Y");
}
