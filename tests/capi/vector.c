#include <stddef.h>
#include <stdint.h>

typedef struct _object PyObject;
extern void Py_IncRef(PyObject *);
extern PyObject *PyVectorcall_Call(PyObject *, PyObject *, PyObject *);
extern PyObject *PyType_FromSpec(void *);

static PyObject *vector(PyObject *self, PyObject **args, size_t n,
                        PyObject *names) {
    n &= SIZE_MAX >> 1;
    PyObject *result = names ? names : n ? args[0] : self;
    Py_IncRef(result);
    return result;
}

static struct member {
    const char *name;
    int type;
    intptr_t offset;
    int flags;
    const char *doc;
} members[] = {{"__vectorcalloffset__", 19, 16, 1, NULL}, {0}};

struct slot {
    int id;
    void *value;
};

PyObject *make_type(void) {
    struct slot slots[] = {{72, members}, {50, (void *)PyVectorcall_Call}, {0}};
    struct {
        const char *name;
        int size, itemsize;
        unsigned flags;
        struct slot *slots;
    } spec = {"native.Vector", 24, 0, 1 << 11, slots};
    return PyType_FromSpec(&spec);
}

void configure(PyObject *obj) {
    *(void **)((char *)obj + 16) = (void *)vector;
}

static PyObject *fallback(PyObject *self, PyObject *args, PyObject *kw) {
    (void)self;
    (void)kw;
    Py_IncRef(args);
    return args;
}

PyObject *make_fallback(void) {
    struct slot slots[] = {{72, members}, {50, (void *)fallback}, {0}};
    struct {
        const char *name;
        int size, itemsize;
        unsigned flags;
        struct slot *slots;
    } spec = {"native.Optional", 24, 0, 1 << 11, slots};
    return PyType_FromSpec(&spec);
}

static PyObject *swap(PyObject *self, PyObject **args, size_t n,
                      PyObject *names) {
    (void)n;
    (void)names;
    PyObject **items = *(PyObject ***)((char *)args[0] + 24);
    PyObject *first = items[0];
    items[0] = items[1];
    items[1] = first;
    Py_IncRef(self);
    return self;
}

void configure_swap(PyObject *obj) {
    *(void **)((char *)obj + 16) = (void *)swap;
}
