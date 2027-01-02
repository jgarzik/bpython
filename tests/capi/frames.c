/* A compiled module adds a synthetic source location to a pending error. */
typedef struct object Object;

extern void PyErr_SetRaisedException(Object *error);
extern void Py_IncRef(Object *obj);
extern int PyTraceBack_Here(Object *frame);
extern Object *PyErr_GetRaisedException(void);
extern Object *PyException_GetTraceback(Object *error);
extern void Py_DecRef(Object *obj);
extern void *_PyThreadState_UncheckedGet(void);
extern void *PyEval_SaveThread(void);
extern void PyEval_RestoreThread(void *state);

Object *append_frame(Object *frame, Object *exc) {
    Py_IncRef(exc);
    PyErr_SetRaisedException(exc);
    if (PyTraceBack_Here(frame) < 0) return 0;
    Object *error = PyErr_GetRaisedException();
    Object *tb = PyException_GetTraceback(error);
    Py_DecRef(error);
    return tb;
}

int detached(void) {
    void *before = _PyThreadState_UncheckedGet();
    void *state = PyEval_SaveThread();
    int empty = _PyThreadState_UncheckedGet() == 0;
    PyEval_RestoreThread(state);
    return before && before == state && empty;
}

/* Cython 3 reads these fields directly from the CPython 3.12 ABI. */
struct exc_info {
    Object *value;
    struct exc_info *previous;
};

struct state {
    void *prefix[12];
    Object *raised;
    struct exc_info *handled;
};

int direct_fields(Object *exc) {
    struct state *state = _PyThreadState_UncheckedGet();
    if (!state || !state->handled || state->handled->value != exc) return 0;
    Py_IncRef(exc);
    PyErr_SetRaisedException(exc);
    int ok = state->raised == exc && state->handled->value == exc;
    Object *raised = PyErr_GetRaisedException();
    if (raised) Py_DecRef(raised);
    if (!ok || state->raised) return 0;

    /* Cython also transfers the active error to the pending slot. */
    state->raised = state->handled->value;
    state->handled->value = 0;
    raised = PyErr_GetRaisedException();
    ok = raised == exc && !state->raised && !state->handled->value;
    state->handled->value = raised;
    return ok;
}
