/* Gives the C API of CPython to extension modules.
 *
 * An extension finds `PyList_Append` and the like through the dynamic loader,
 * but the bpython executable exports no symbols. So this file writes a shared
 * object that has nothing but a symbol table, and loads it for all to see. Its
 * symbols are absolute: they are the addresses that the functions and data
 * have in this process. */
#define _GNU_SOURCE

#include "capi_symbols.h"

#include <dlfcn.h>
#include <elf.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#if defined(__x86_64__)
#define MACHINE EM_X86_64
#elif defined(__aarch64__)
#define MACHINE EM_AARCH64
#else
#error "capi_symbols_shim.c: unknown architecture"
#endif

/* The largest page size of the architectures above. */
#define SEGMENT_ALIGN 65536u
#define SEGMENTS 3u
#define DYNAMIC_ENTRIES 7u

static const char LIBRARY_NAME[] = "libbpython-capi.so";

/* Where the parts of the file start. */
struct layout {
    size_t dynamic, symbols, hash, strings, strings_size, total;
    uint32_t buckets;
};

static size_t align_up(size_t n, size_t to) { return (n + to - 1) / to * to; }

static struct layout plan(const struct capi_symbol *table, size_t n) {
    struct layout at;
    at.buckets = (uint32_t)n | 1u;
    at.dynamic = align_up(
        sizeof(Elf64_Ehdr) + SEGMENTS * sizeof(Elf64_Phdr), 16);
    at.symbols = at.dynamic + DYNAMIC_ENTRIES * sizeof(Elf64_Dyn);
    at.hash = at.symbols + (n + 1) * sizeof(Elf64_Sym);
    at.strings = at.hash + (2 + at.buckets + n + 1) * sizeof(uint32_t);
    at.strings_size = 1 + sizeof(LIBRARY_NAME);
    for (size_t i = 0; i < n; i++) {
        at.strings_size += strlen(table[i].name) + 1;
    }
    at.total = at.strings + at.strings_size;
    return at;
}

static void write_headers(char *image, const struct layout *at) {
    Elf64_Ehdr header = {
        .e_type = ET_DYN, .e_machine = MACHINE, .e_version = EV_CURRENT,
        .e_phoff = sizeof(Elf64_Ehdr), .e_ehsize = sizeof(Elf64_Ehdr),
        .e_phentsize = sizeof(Elf64_Phdr), .e_phnum = SEGMENTS,
    };
    memcpy(header.e_ident, ELFMAG, SELFMAG);
    header.e_ident[EI_CLASS] = ELFCLASS64;
    header.e_ident[EI_DATA] = ELFDATA2LSB;
    header.e_ident[EI_VERSION] = EV_CURRENT;
    memcpy(image, &header, sizeof(header));

    size_t dynamic_size = DYNAMIC_ENTRIES * sizeof(Elf64_Dyn);
    Elf64_Phdr segments[SEGMENTS] = {
        { .p_type = PT_LOAD, .p_flags = PF_R | PF_W, .p_filesz = at->total,
          .p_memsz = at->total, .p_align = SEGMENT_ALIGN },
        { .p_type = PT_DYNAMIC, .p_flags = PF_R | PF_W,
          .p_offset = at->dynamic, .p_vaddr = at->dynamic,
          .p_paddr = at->dynamic, .p_filesz = dynamic_size,
          .p_memsz = dynamic_size, .p_align = 8 },
        /* Without this header, glibc can treat the symbol table as
         * requiring an executable stack and reject it at dlopen. */
        { .p_type = PT_GNU_STACK, .p_flags = PF_R | PF_W, .p_align = 16 },
    };
    memcpy(image + sizeof(header), segments, sizeof(segments));

    /* The last entry stays DT_NULL. The name is the first string. */
    Elf64_Dyn dynamic[DYNAMIC_ENTRIES] = {
        { .d_tag = DT_HASH, .d_un.d_ptr = at->hash },
        { .d_tag = DT_SYMTAB, .d_un.d_ptr = at->symbols },
        { .d_tag = DT_STRTAB, .d_un.d_ptr = at->strings },
        { .d_tag = DT_STRSZ, .d_un.d_val = at->strings_size },
        { .d_tag = DT_SYMENT, .d_un.d_val = sizeof(Elf64_Sym) },
        { .d_tag = DT_SONAME, .d_un.d_val = 1 },
    };
    memcpy(image + at->dynamic, dynamic, sizeof(dynamic));
}

/* The hash function of the System V ABI. */
static uint32_t symbol_hash(const char *name) {
    uint32_t h = 0;
    for (; *name != '\0'; name++) {
        h = (h << 4) + (unsigned char)*name;
        uint32_t high = h & 0xf0000000u;
        h = (h ^ (high >> 24)) & ~high;
    }
    return h;
}

static void write_symbols(char *image, const struct layout *at,
    const struct capi_symbol *table, size_t n) {
    Elf64_Sym *symbols = (Elf64_Sym *)(void *)(image + at->symbols);
    uint32_t *hash = (uint32_t *)(void *)(image + at->hash);
    uint32_t *buckets = hash + 2;
    uint32_t *chains = buckets + at->buckets;
    char *strings = image + at->strings;

    hash[0] = at->buckets;
    hash[1] = (uint32_t)n + 1;
    memcpy(strings + 1, LIBRARY_NAME, sizeof(LIBRARY_NAME));
    size_t used = 1 + sizeof(LIBRARY_NAME);

    for (size_t i = 0; i < n; i++) {
        const struct capi_symbol *s = &table[i];
        size_t length = strlen(s->name) + 1;
        uint32_t index = (uint32_t)i + 1;
        symbols[index] = (Elf64_Sym){
            .st_name = (uint32_t)used,
            .st_info = ELF64_ST_INFO(STB_GLOBAL,
                s->is_data ? STT_OBJECT : STT_FUNC),
            .st_shndx = SHN_ABS,
            .st_value = s->address,
            .st_size = 8,
        };
        memcpy(strings + used, s->name, length);
        used += length;

        uint32_t bucket = symbol_hash(s->name) % at->buckets;
        chains[index] = buckets[bucket];
        buckets[bucket] = index;
    }
}

static int write_all(int fd, const char *data, size_t size) {
    while (size > 0) {
        ssize_t n = write(fd, data, size);
        if (n < 0 && errno == EINTR) { continue; }
        if (n <= 0) { return -1; }
        data += n;
        size -= (size_t)n;
    }
    return 0;
}

static void *load_image(const char *image, size_t size) {
    int fd = memfd_create(LIBRARY_NAME, MFD_CLOEXEC);
    if (fd < 0) { return NULL; }
    void *library = NULL;
    if (write_all(fd, image, size) == 0) {
        char path[40];
        (void)snprintf(path, sizeof(path), "/proc/self/fd/%d", fd);
        library = dlopen(path, RTLD_NOW | RTLD_GLOBAL);
    }
    (void)close(fd);
    return library;
}

void *capi_symbols_load(const struct capi_symbol *table, size_t n) {
    struct layout at = plan(table, n);
    char *image = calloc(1, at.total);
    if (image == NULL) { return NULL; }
    write_headers(image, &at);
    write_symbols(image, &at, table, n);
    void *library = load_image(image, at.total);
    free(image);
    return library;
}
