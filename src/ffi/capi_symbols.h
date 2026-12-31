/* The symbols that extension modules can link to. */
#ifndef BPYTHON_CAPI_SYMBOLS_H
#define BPYTHON_CAPI_SYMBOLS_H

#include <stddef.h>
#include <stdint.h>

struct capi_symbol {
    const char *name;
    uint64_t address;
    int is_data;
};

/* The symbols of all functions, which end with a NULL name. */
extern const struct capi_symbol capi_function_symbols[];

/* Makes the symbols visible to every library loaded from now on. Returns the
 * handle of the library that has them, or NULL; dlerror() may say why. */
void *capi_symbols_load(const struct capi_symbol *table, size_t n);

#endif
