/* Extension thread attachment and Python's non-owner locks. */
#include "capi.h"
#include "c_stack.h"

#include <errno.h>
#include <semaphore.h>
#include <stdlib.h>
#include <string.h>

int capi_PyGILState_Check(void) {
    return c_stack_attached();
}

void *capi_PyEval_SaveThread(void) {
    return c_stack_detach(capi_PyThreadState_Get());
}

void capi_PyEval_RestoreThread(void *state) {
    c_stack_restore(state);
}

/* Another thread may release the lock, so a mutex won't do. */
void *capi_PyThread_allocate_lock(void) {
    sem_t *lock = malloc(sizeof(*lock));
    if (lock && sem_init(lock, 0, 1) != 0) {
        free(lock);
        return NULL;
    }
    return lock;
}

void capi_PyThread_free_lock(void *lock) {
    sem_destroy(lock);
    free(lock);
}

int capi_PyThread_acquire_lock(void *lock, int wait) {
    int status;
    do {
        status = wait ? sem_wait(lock) : sem_trywait(lock);
    } while (status != 0 && errno == EINTR);
    return status == 0;
}

void capi_PyThread_release_lock(void *lock) {
    sem_post(lock);
}

void *capi__PyThreadState_UncheckedGet(void) {
    return c_stack_attached() ? capi_PyThreadState_Get() : NULL;
}

void *capi_PyInterpreterState_Get(void) {
    void *current;
    memcpy(&current, (char *)capi_PyThreadState_Get() + 16, sizeof(current));
    return current;
}

int64_t capi_PyInterpreterState_GetID(void *interpreter) {
    if (interpreter == capi_PyInterpreterState_Main()) return 0;
    if (interpreter && interpreter == capi_PyInterpreterState_Get())
        return capi__PyBp_CurrentInterpreterID();
    capi__PyBp_SystemError("interpreter is not active on this thread");
    return -1;
}

PyObject *capi_PyThreadState_GetFrame(void *state) {
    if (state != capi_PyThreadState_Get()) return NULL;
    return capi__PyBp_CurrentFrame();
}

/* The Python code constructor takes free and cell variables at the end.
 * Keep the differing C signature and integer widths in this shim. */
PyObject *capi_PyUnstable_Code_NewWithPosOnlyArgs(
    int argc, int posonly, int kwonly, int locals, int stack, int flags,
    PyObject *code, PyObject *consts, PyObject *names, PyObject *varnames,
    PyObject *freevars, PyObject *cellvars, PyObject *filename, PyObject *name,
    PyObject *qualname, int line, PyObject *lines, PyObject *exceptions) {
    const int64_t numbers[] = {
        argc, posonly, kwonly, locals, stack, flags, line
    };
    PyObject *values[] = {
        code, consts, names, varnames, filename, name, qualname,
        lines, exceptions, freevars, cellvars
    };
    return capi__PyBp_NewCode(numbers, values);
}
