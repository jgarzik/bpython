/* Probe the same detached interval that Py_BEGIN_ALLOW_THREADS opens. */
#include <stddef.h>

struct state {
    struct state *prev, *next;
    void *interp;
};
extern void *PyInterpreterState_Main(void);
extern struct state *PyThreadState_Get(void);
extern int PyGILState_Check(void);
extern int PyGILState_Ensure(void);
extern void PyGILState_Release(int state);
extern struct state *PyEval_SaveThread(void);
extern void PyEval_RestoreThread(struct state *);
extern int Py_EnterRecursiveCall(const char *);
extern void Py_LeaveRecursiveCall(void);
extern int PyThread_acquire_lock(void *, int);

int attachment(void) {
    struct state *state = PyThreadState_Get();
    int ok = PyGILState_Check() && state && state->interp &&
        state->interp == PyInterpreterState_Main();
    struct state *saved = PyEval_SaveThread();
    ok &= saved == state && !PyGILState_Check();
    int previous = PyGILState_Ensure();
    ok &= previous == 1 && PyGILState_Check() && PyThreadState_Get() == state;
    struct state *nested = PyEval_SaveThread();
    ok &= nested == state && !PyGILState_Check();
    PyEval_RestoreThread(nested);
    PyGILState_Release(previous);
    ok &= !PyGILState_Check();
    PyEval_RestoreThread(saved);
    return ok && PyGILState_Check() && PyThreadState_Get() == state;
}

int wait_unlocked(void *lock) {
    struct state *saved = PyEval_SaveThread();
    int status = PyThread_acquire_lock(lock, 1);
    PyEval_RestoreThread(saved);
    return status;
}

int recurse(int limit) {
    int n = 0;
    while (n < limit && !Py_EnterRecursiveCall(" in test")) ++n;
    for (int i = 0; i < n; ++i) Py_LeaveRecursiveCall();
    return n == limit;
}
