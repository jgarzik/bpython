/* C code on the second stack of a thread (see ctypes_shim.c), as the C API
 * sees it. */
#ifndef BPYTHON_C_STACK_H
#define BPYTHON_C_STACK_H

#include <stdint.h>

/* Lets the interpreter run callback number `user`, and returns when it is
 * done. The callback finds its arguments in `args` and leaves its result in
 * `result`. */
void c_stack_callback(uint64_t user, void *result, void **args);

/* Enter and leave an attached interval within a detached ctypes call. */
int c_stack_ensure_gil(void);
int c_stack_attached(void);
void *c_stack_state(void *interpreter);
void *c_stack_detach(void *state);
void c_stack_restore(void *state);
void c_stack_release_gil(int previous);

/* From now on C code may call back, so all calls use a second stack. */
void c_stack_expect_callbacks(void);

#endif
