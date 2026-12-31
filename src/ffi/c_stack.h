/* C code on the second stack of a thread (see ctypes_shim.c), as the C API
 * sees it. */
#ifndef BPYTHON_C_STACK_H
#define BPYTHON_C_STACK_H

#include <stdint.h>

/* Lets the interpreter run callback number `user`, and returns when it is
 * done. The callback finds its arguments in `args` and leaves its result in
 * `result`. */
void c_stack_callback(uint64_t user, void *result, void **args);

/* From now on C code may call back, so all calls use a second stack. */
void c_stack_expect_callbacks(void);

#endif
