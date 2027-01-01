/* Extension thread attachment and Python's non-owner locks. */
#include "capi.h"
#include "c_stack.h"

#include <errno.h>
#include <semaphore.h>
#include <stdlib.h>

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
