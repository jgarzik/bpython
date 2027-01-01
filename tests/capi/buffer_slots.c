/* The exporter needs the original Py_buffer, even after slicing a view. */
#include <stddef.h>

typedef struct _object PyObject;
typedef struct {
    void *data;
    PyObject *obj;
    ptrdiff_t len, itemsize;
    int readonly, ndim;
    char *format;
    ptrdiff_t *shape, *strides, *suboffsets;
    void *internal;
} View;

extern void Py_IncRef(PyObject *);
extern void PyErr_SetString(PyObject *, const char *);
extern PyObject *PyExc_BufferError;

static int values[] = {1, 2, 3, 4, 5, 6};
static ptrdiff_t shape[] = {2, 3};
static ptrdiff_t strides[] = {12, -4};
static int count;

int acquire(PyObject *obj, View *view, int flags) {
    if ((flags & 24) != 24) {
        PyErr_SetString(PyExc_BufferError, "strides required");
        return -1;
    }
    *view = (View) {values + 2, obj, sizeof(values), sizeof(int), 0, 2, "i",
                    shape, strides, NULL, &count};
    Py_IncRef(obj);
    count++;
    return 0;
}

void release(PyObject *obj, View *view) {
    if (view->obj == obj && view->internal == &count &&
        view->data == values + 2 && view->strides == strides) count--;
}

int exports(void) { return count; }
int first(void) { return values[0]; }
