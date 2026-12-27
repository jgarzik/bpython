/*
 * Pure C11 dlopen shim for Python's `readline` module (`libreadline` /
 * `libedit`).
 *
 * Uses `dlopen(..., RTLD_LAZY | RTLD_LOCAL)` at runtime so bpython has
 * zero compile-time or link-time dependency on GPL libraries.  If neither
 * libreadline nor libedit is present on the host, `import readline` raises
 * ModuleNotFoundError cleanly.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <poll.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

extern uint64_t bp_peek_shim_signals(void);
extern uint64_t bp_shim_signal_seq(void);

#define BP_LOAD_SYM(handle, dst, sym_name) do { \
    void *_bp_s = dlsym((handle), (sym_name)); \
    if (_bp_s == NULL) { return 0; } \
    memcpy(&(dst), &_bp_s, sizeof(dst)); \
} while (0)

#define BP_LOAD_OPT(handle, dst, sym_name) do { \
    void *_bp_s = dlsym((handle), (sym_name)); \
    if (_bp_s != NULL) { memcpy(&(dst), &_bp_s, sizeof(dst)); } \
} while (0)

typedef struct {
    char *line;
    char *timestamp;
    void *data;
} bp_hist_entry;

typedef int (*rl_hook_fn)(void);
typedef int (*rl_getc_fn)(FILE *);
typedef char *(*rl_compentry_fn)(const char *, int);
typedef char **(*rl_completion_fn)(const char *, int, int);
typedef void (*rl_compdisp_fn)(char **, int, int);

typedef void (*fn_using_history)(void);
typedef void (*fn_clear_history)(void);
typedef void (*fn_add_history)(const char *);
typedef bp_hist_entry *(*fn_history_get)(int);
typedef bp_hist_entry *(*fn_replace_history_entry)(int, const char *, void *);
typedef bp_hist_entry *(*fn_remove_history)(int);
typedef void *(*fn_free_history_entry)(bp_hist_entry *);
typedef int (*fn_read_history)(const char *);
typedef int (*fn_write_history)(const char *);
typedef int (*fn_append_history)(int, const char *);
typedef int (*fn_history_truncate_file)(const char *, int);
typedef int (*fn_rl_initialize)(void);
typedef int (*fn_rl_parse_and_bind)(char *);
typedef int (*fn_rl_read_init_file)(const char *);
typedef int (*fn_rl_insert_text)(const char *);
typedef void (*fn_rl_redisplay)(void);
typedef int (*fn_rl_variable_bind)(const char *, const char *);
typedef char *(*fn_readline)(const char *);
typedef char **(*fn_rl_completion_matches)(const char *, rl_compentry_fn);

static pthread_mutex_t g_rl_load_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_rl_state = 0; /* 0=unloaded, 1=ok, -1=failed */
static void *g_rl_so = NULL;

static fn_using_history p_using_history = NULL;
static fn_clear_history p_clear_history = NULL;
static fn_add_history p_add_history = NULL;
static fn_history_get p_history_get = NULL;
static fn_replace_history_entry p_replace_history_entry = NULL;
static fn_remove_history p_remove_history = NULL;
static fn_free_history_entry p_free_history_entry = NULL;
static fn_read_history p_read_history = NULL;
static fn_write_history p_write_history = NULL;
static fn_append_history p_append_history = NULL;
static fn_history_truncate_file p_history_truncate_file = NULL;
static fn_rl_initialize p_rl_initialize = NULL;
static fn_rl_parse_and_bind p_rl_parse_and_bind = NULL;
static fn_rl_read_init_file p_rl_read_init_file = NULL;
static fn_rl_insert_text p_rl_insert_text = NULL;
static fn_rl_redisplay p_rl_redisplay = NULL;
static fn_rl_variable_bind p_rl_variable_bind = NULL;
static fn_readline p_readline = NULL;
static fn_rl_completion_matches p_rl_completion_matches = NULL;

static int *p_history_length = NULL;
static int *p_history_base = NULL;
static int *p_rl_readline_version = NULL;
static const char **p_rl_library_version = NULL;
static const char **p_rl_readline_name = NULL;
static char **p_rl_line_buffer = NULL;
static int *p_rl_completion_type = NULL;
static int *p_rl_completion_append_character = NULL;
static const char **p_rl_completer_word_break_characters = NULL;
static int *p_rl_catch_signals = NULL;
static FILE **p_rl_instream = NULL;
static FILE **p_rl_outstream = NULL;
static rl_hook_fn *p_rl_startup_hook = NULL;
static rl_hook_fn *p_rl_pre_input_hook = NULL;
static rl_getc_fn *p_rl_getc_function = NULL;
static int *p_rl_done = NULL;
static rl_completion_fn *p_rl_attempted_completion_function = NULL;
static rl_compdisp_fn *p_rl_completion_display_matches_hook = NULL;

/* Python-visible readline state. */
static int g_py_history_length = -1;
static int g_auto_history = 1;
static int g_begidx = 0;
static int g_endidx = 0;
static int g_hooks_mask = 0; /* 1=startup, 2=pre_input, 4=completer, 8=display */
static char *g_owned_delims = NULL;

/* Callback event pump for interactive `readline(prompt)` calls. */
#define BP_REV_NONE      0
#define BP_REV_DONE      1
#define BP_REV_STARTUP   2
#define BP_REV_PRE_INPUT 3
#define BP_REV_COMPLETE  4
#define BP_REV_DISPLAY   5
#define BP_REV_SIGNAL    6

static pthread_mutex_t g_rl_call_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_rl_ev_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_rl_ev_cv = PTHREAD_COND_INITIALIZER;
static pthread_t g_rl_worker;
static int g_rl_worker_active = 0;
static int g_rl_ev_kind = BP_REV_NONE;
static int g_rl_reply_ready = 0;

static char *g_rl_prompt = NULL;
static char *g_rl_result = NULL;
static int g_rl_eof = 0; /* 0=ok, 1=eof, 2=interrupted */
static int g_rl_cancel = 0;
static int g_rl_interrupted = 0;
static uint64_t g_rl_start_sig_seq = 0;
static uint64_t g_rl_ev_sig_seq = 0;

static char *g_ev_text = NULL;
static int g_ev_state = 0;
static char **g_ev_matches = NULL;
static int g_ev_nmatches = 0;
static int g_ev_max_len = 0;

static int g_reply_has_str = 0;
static char *g_reply_str = NULL;

static int bp_utf8_byte_to_char(const char *s, int byte_off) {
    if (s == NULL || byte_off <= 0) { return 0; }
    int ch = 0;
    for (int i = 0; i < byte_off && s[i] != '\0'; i++) {
        if (((unsigned char)s[i] & 0xC0u) != 0x80u) { ch++; }
    }
    return ch;
}

static void bp_rl_pump_event(int kind) {
    pthread_mutex_lock(&g_rl_ev_mu);
    g_rl_ev_kind = kind;
    g_rl_reply_ready = 0;
    pthread_cond_broadcast(&g_rl_ev_cv);
    while (!g_rl_reply_ready) {
        pthread_cond_wait(&g_rl_ev_cv, &g_rl_ev_mu);
    }
    pthread_mutex_unlock(&g_rl_ev_mu);
}

static int bp_rl_startup_trampoline(void) {
    if ((g_hooks_mask & 1) == 0) { return 0; }
    bp_rl_pump_event(BP_REV_STARTUP);
    return 0;
}

static int bp_rl_pre_input_trampoline(void) {
    if ((g_hooks_mask & 2) == 0) { return 0; }
    bp_rl_pump_event(BP_REV_PRE_INPUT);
    return 0;
}

static char *bp_rl_compentry_trampoline(const char *text, int state) {
    if ((g_hooks_mask & 4) == 0) { return NULL; }
    free(g_ev_text);
    g_ev_text = (text != NULL) ? strdup(text) : strdup("");
    g_ev_state = state;
    bp_rl_pump_event(BP_REV_COMPLETE);
    if (!g_reply_has_str || g_reply_str == NULL) {
        return NULL;
    }
    char *out = strdup(g_reply_str);
    return out;
}

static char **bp_rl_attempted_completion_trampoline(const char *text,
    int start, int end) {
    if ((g_hooks_mask & 4) == 0 || p_rl_completion_matches == NULL) {
        return NULL;
    }
    const char *lb = (p_rl_line_buffer != NULL) ? *p_rl_line_buffer : NULL;
    g_begidx = bp_utf8_byte_to_char(lb, start);
    g_endidx = bp_utf8_byte_to_char(lb, end);
    if (p_rl_completion_append_character != NULL) {
        *p_rl_completion_append_character = '\0';
    }
    return p_rl_completion_matches(text, bp_rl_compentry_trampoline);
}

static void bp_rl_display_trampoline(char **matches, int num_matches,
    int max_len) {
    if ((g_hooks_mask & 8) == 0) { return; }
    g_ev_matches = matches;
    g_ev_nmatches = num_matches;
    g_ev_max_len = max_len;
    bp_rl_pump_event(BP_REV_DISPLAY);
    g_ev_matches = NULL;
    g_ev_nmatches = 0;
}

static int bp_rl_sig_arrived(void) {
    return __atomic_load_n(&g_rl_cancel, __ATOMIC_ACQUIRE) != 0
        || bp_peek_shim_signals() != 0
        || bp_shim_signal_seq() != __atomic_load_n(&g_rl_start_sig_seq, __ATOMIC_ACQUIRE);
}

static int bp_rl_getc(FILE *stream) {
    int fd = (stream != NULL) ? fileno(stream) : STDIN_FILENO;
    for (;;) {
        if (bp_rl_sig_arrived()) {
            __atomic_store_n(&g_rl_ev_sig_seq, bp_shim_signal_seq(),
                __ATOMIC_RELEASE);
            bp_rl_pump_event(BP_REV_SIGNAL);
            if (g_reply_has_str) {
                __atomic_store_n(&g_rl_interrupted, 1, __ATOMIC_RELEASE);
                if (p_rl_done != NULL) { *p_rl_done = 1; }
                return EOF;
            }
            continue;
        }
        struct pollfd pfd;
        pfd.fd = fd;
        pfd.events = POLLIN;
        pfd.revents = 0;
        int pr = poll(&pfd, 1, 25);
        if (pr < 0) {
            if (errno == EINTR) { continue; }
            return EOF;
        }
        if (pr == 0) { continue; }
        unsigned char c = 0;
        ssize_t nr = read(fd, &c, 1);
        if (nr == 1) { return (int)c; }
        if (nr == 0) { return EOF; }
        if (errno == EINTR) { continue; }
        return EOF;
    }
}

static int bp_rl_load_locked(void) {
    static const char *const candidates[] = {
        "libreadline.so.8",
        "libreadline.so",
        "libreadline.so.7",
        "libedit.so.2",
    };
    void *h = NULL;
    for (size_t i = 0; i < sizeof(candidates) / sizeof(candidates[0]); i++) {
        h = dlopen(candidates[i], RTLD_LAZY | RTLD_LOCAL);
        if (h != NULL) { break; }
    }
    if (h == NULL) { return 0; }
    BP_LOAD_SYM(h, p_using_history, "using_history");
    BP_LOAD_SYM(h, p_clear_history, "clear_history");
    BP_LOAD_SYM(h, p_add_history, "add_history");
    BP_LOAD_SYM(h, p_history_get, "history_get");
    BP_LOAD_SYM(h, p_replace_history_entry, "replace_history_entry");
    BP_LOAD_SYM(h, p_remove_history, "remove_history");
    BP_LOAD_OPT(h, p_free_history_entry, "free_history_entry");
    BP_LOAD_SYM(h, p_read_history, "read_history");
    BP_LOAD_SYM(h, p_write_history, "write_history");
    BP_LOAD_OPT(h, p_append_history, "append_history");
    BP_LOAD_OPT(h, p_history_truncate_file, "history_truncate_file");
    BP_LOAD_SYM(h, p_rl_initialize, "rl_initialize");
    BP_LOAD_SYM(h, p_rl_parse_and_bind, "rl_parse_and_bind");
    BP_LOAD_SYM(h, p_rl_read_init_file, "rl_read_init_file");
    BP_LOAD_SYM(h, p_rl_insert_text, "rl_insert_text");
    BP_LOAD_SYM(h, p_rl_redisplay, "rl_redisplay");
    BP_LOAD_OPT(h, p_rl_variable_bind, "rl_variable_bind");
    BP_LOAD_SYM(h, p_readline, "readline");
    BP_LOAD_OPT(h, p_rl_completion_matches, "rl_completion_matches");

    p_history_length = (int *)dlsym(h, "history_length");
    p_history_base = (int *)dlsym(h, "history_base");
    p_rl_readline_version = (int *)dlsym(h, "rl_readline_version");
    p_rl_library_version = (const char **)dlsym(h, "rl_library_version");
    p_rl_readline_name = (const char **)dlsym(h, "rl_readline_name");
    p_rl_line_buffer = (char **)dlsym(h, "rl_line_buffer");
    p_rl_completion_type = (int *)dlsym(h, "rl_completion_type");
    p_rl_completion_append_character =
        (int *)dlsym(h, "rl_completion_append_character");
    p_rl_completer_word_break_characters =
        (const char **)dlsym(h, "rl_completer_word_break_characters");
    p_rl_catch_signals = (int *)dlsym(h, "rl_catch_signals");
    p_rl_instream = (FILE **)dlsym(h, "rl_instream");
    p_rl_outstream = (FILE **)dlsym(h, "rl_outstream");
    p_rl_startup_hook = (rl_hook_fn *)dlsym(h, "rl_startup_hook");
    p_rl_pre_input_hook = (rl_hook_fn *)dlsym(h, "rl_pre_input_hook");
    p_rl_getc_function = (rl_getc_fn *)dlsym(h, "rl_getc_function");
    p_rl_done = (int *)dlsym(h, "rl_done");
    p_rl_attempted_completion_function =
        (rl_completion_fn *)dlsym(h, "rl_attempted_completion_function");
    p_rl_completion_display_matches_hook =
        (rl_compdisp_fn *)dlsym(h, "rl_completion_display_matches_hook");

    if (p_history_length == NULL) { return 0; }

    p_using_history();
    if (p_rl_readline_name != NULL) { *p_rl_readline_name = "python"; }
    if (p_rl_catch_signals != NULL) { *p_rl_catch_signals = 0; }
    if (p_rl_getc_function != NULL) { *p_rl_getc_function = bp_rl_getc; }
    if (p_rl_outstream != NULL && !isatty(STDOUT_FILENO)) {
        *p_rl_outstream = stderr;
    }
    if (p_rl_variable_bind != NULL) {
        (void)p_rl_variable_bind("enable-meta-key", "off");
    }
    if (p_rl_startup_hook != NULL) {
        *p_rl_startup_hook = bp_rl_startup_trampoline;
    }
    if (p_rl_pre_input_hook != NULL) {
        *p_rl_pre_input_hook = bp_rl_pre_input_trampoline;
    }
    if (p_rl_attempted_completion_function != NULL) {
        *p_rl_attempted_completion_function =
            bp_rl_attempted_completion_trampoline;
    }
    (void)p_rl_initialize();
    g_owned_delims = strdup(" \t\n`~!@#$%^&*()-=+[{]}\\|;:'\",<>/?");
    if (p_rl_completer_word_break_characters != NULL && g_owned_delims != NULL) {
        *p_rl_completer_word_break_characters = g_owned_delims;
    }
    g_rl_so = h;
    return 1;
}

int32_t bp_rl_init(int32_t *ver_out, size_t vcap, uint8_t *lv_buf, size_t lv_cap) {
    pthread_mutex_lock(&g_rl_load_mu);
    if (g_rl_state == 0) {
        g_rl_state = bp_rl_load_locked() ? 1 : -1;
    }
    int ok = (g_rl_state == 1);
    pthread_mutex_unlock(&g_rl_load_mu);
    if (!ok) { return 0; }
    if (ver_out != NULL && vcap >= 1) {
        ver_out[0] = (p_rl_readline_version != NULL)
            ? (int32_t)(*p_rl_readline_version) : 0x0800;
    }
    const char *lv = (p_rl_library_version != NULL && *p_rl_library_version != NULL)
        ? *p_rl_library_version : "unknown";
    size_t n = strlen(lv);
    if (n > lv_cap) { n = lv_cap; }
    if (lv_buf != NULL && n > 0) { memcpy(lv_buf, lv, n); }
    if (ver_out != NULL && vcap >= 2) { ver_out[1] = (int32_t)n; }
    return 1;
}

void bp_rl_set_hooks_mask(int32_t mask) {
    g_hooks_mask = (int)mask;
    if (p_rl_completion_display_matches_hook != NULL) {
        *p_rl_completion_display_matches_hook =
            ((mask & 8) != 0) ? bp_rl_display_trampoline : NULL;
    }
}

void bp_rl_set_auto_history(int32_t enabled) {
    g_auto_history = enabled ? 1 : 0;
}

void bp_rl_clear_history(void) {
    if (g_rl_state == 1) { p_clear_history(); }
}

void bp_rl_add_history(const uint8_t *line, size_t len) {
    if (g_rl_state != 1) { return; }
    char *s = (char *)malloc(len + 1);
    if (s == NULL) { return; }
    if (len > 0 && line != NULL) { memcpy(s, line, len); }
    s[len] = '\0';
    p_add_history(s);
    free(s);
}

int32_t bp_rl_get_current_history_length(void) {
    if (g_rl_state != 1 || p_history_length == NULL) { return 0; }
    return (int32_t)(*p_history_length);
}

int32_t bp_rl_get_history_length(void) {
    return (int32_t)g_py_history_length;
}

void bp_rl_set_history_length(int32_t n) {
    g_py_history_length = (int)n;
}

static int32_t bp_rl_copy_full(const char *s, uint8_t *dst, size_t cap) {
    size_t n = strlen(s);
    size_t cp = (n > cap) ? cap : n;
    if (dst != NULL && cp > 0) { memcpy(dst, s, cp); }
    if (n > 2147483647u) { n = 2147483647u; }
    return (int32_t)n;
}

int32_t bp_rl_get_history_item(int32_t idx, uint8_t *dst, size_t cap) {
    if (g_rl_state != 1 || idx <= 0) { return -1; }
    bp_hist_entry *e = p_history_get((int)idx);
    if (e == NULL || e->line == NULL) { return -1; }
    return bp_rl_copy_full(e->line, dst, cap);
}

int32_t bp_rl_replace_history_item(int32_t pos, const uint8_t *line, size_t len) {
    if (g_rl_state != 1 || p_history_length == NULL) { return -1; }
    if (pos < 0 || pos >= *p_history_length) { return -1; }
    char *s = (char *)malloc(len + 1);
    if (s == NULL) { return -1; }
    if (len > 0 && line != NULL) { memcpy(s, line, len); }
    s[len] = '\0';
    bp_hist_entry *old = p_replace_history_entry((int)pos, s, NULL);
    free(s);
    if (old == NULL) { return -1; }
    if (p_free_history_entry != NULL) {
        (void)p_free_history_entry(old);
    } else {
        free(old->line);
        free(old);
    }
    return 0;
}

int32_t bp_rl_remove_history_item(int32_t pos) {
    if (g_rl_state != 1 || p_history_length == NULL) { return -1; }
    if (pos < 0 || pos >= *p_history_length) { return -1; }
    bp_hist_entry *old = p_remove_history((int)pos);
    if (old == NULL) { return -1; }
    if (p_free_history_entry != NULL) {
        (void)p_free_history_entry(old);
    } else {
        free(old->line);
        free(old);
    }
    return 0;
}

static char *bp_dup_opt_path(const uint8_t *path, size_t plen) {
    if (path == NULL || plen == 0) { return NULL; }
    char *s = (char *)malloc(plen + 1);
    if (s == NULL) { return NULL; }
    memcpy(s, path, plen);
    s[plen] = '\0';
    return s;
}

int32_t bp_rl_read_history_file(const uint8_t *path, size_t plen) {
    if (g_rl_state != 1) { return ENOSYS; }
    char *p = bp_dup_opt_path(path, plen);
    int rc = p_read_history(p);
    free(p);
    return (int32_t)rc;
}

int32_t bp_rl_write_history_file(const uint8_t *path, size_t plen) {
    if (g_rl_state != 1) { return ENOSYS; }
    char *p = bp_dup_opt_path(path, plen);
    int rc = p_write_history(p);
    if (rc == 0 && g_py_history_length >= 0 && p_history_truncate_file != NULL) {
        rc = p_history_truncate_file(p, g_py_history_length);
    }
    free(p);
    return (int32_t)rc;
}

int32_t bp_rl_append_history_file(int32_t nelem, const uint8_t *path, size_t plen) {
    if (g_rl_state != 1 || p_append_history == NULL) { return ENOSYS; }
    char *p = bp_dup_opt_path(path, plen);
    int rc = p_append_history((int)nelem, p);
    if (rc == 0 && g_py_history_length >= 0 && p_history_truncate_file != NULL) {
        rc = p_history_truncate_file(p, g_py_history_length);
    }
    free(p);
    return (int32_t)rc;
}

void bp_rl_parse_and_bind(const uint8_t *line, size_t len) {
    if (g_rl_state != 1) { return; }
    char *s = (char *)malloc(len + 1);
    if (s == NULL) { return; }
    if (len > 0 && line != NULL) { memcpy(s, line, len); }
    s[len] = '\0';
    (void)p_rl_parse_and_bind(s);
    free(s);
}

int32_t bp_rl_read_init_file(const uint8_t *path, size_t plen) {
    if (g_rl_state != 1) { return ENOSYS; }
    char *p = bp_dup_opt_path(path, plen);
    int rc = p_rl_read_init_file(p);
    free(p);
    return (int32_t)rc;
}

void bp_rl_insert_text(const uint8_t *text, size_t len) {
    if (g_rl_state != 1) { return; }
    char *s = (char *)malloc(len + 1);
    if (s == NULL) { return; }
    if (len > 0 && text != NULL) { memcpy(s, text, len); }
    s[len] = '\0';
    (void)p_rl_insert_text(s);
    free(s);
}

void bp_rl_redisplay(void) {
    if (g_rl_state == 1) { p_rl_redisplay(); }
}

int32_t bp_rl_get_line_buffer(uint8_t *dst, size_t cap) {
    if (g_rl_state != 1 || p_rl_line_buffer == NULL || *p_rl_line_buffer == NULL) {
        return 0;
    }
    return bp_rl_copy_full(*p_rl_line_buffer, dst, cap);
}

int32_t bp_rl_get_begidx(void) { return (int32_t)g_begidx; }
int32_t bp_rl_get_endidx(void) { return (int32_t)g_endidx; }

int32_t bp_rl_get_completion_type(void) {
    if (g_rl_state != 1 || p_rl_completion_type == NULL) { return 0; }
    return (int32_t)(*p_rl_completion_type);
}

int32_t bp_rl_get_completer_delims(uint8_t *dst, size_t cap) {
    if (g_rl_state != 1 || p_rl_completer_word_break_characters == NULL
        || *p_rl_completer_word_break_characters == NULL) {
        return 0;
    }
    return bp_rl_copy_full(*p_rl_completer_word_break_characters, dst, cap);
}

void bp_rl_set_completer_delims(const uint8_t *s, size_t len) {
    if (g_rl_state != 1 || p_rl_completer_word_break_characters == NULL) {
        return;
    }
    char *copy = (char *)malloc(len + 1);
    if (copy == NULL) { return; }
    if (len > 0 && s != NULL) { memcpy(copy, s, len); }
    copy[len] = '\0';
    free(g_owned_delims);
    g_owned_delims = copy;
    *p_rl_completer_word_break_characters = copy;
}

/* ---- Interactive readline() worker & event pump ----------------------- */

static int bp_rl_wait_event_locked(void) {
    while (g_rl_ev_kind == BP_REV_NONE) {
        if (bp_rl_sig_arrived()) {
            __atomic_store_n(&g_rl_cancel, 1, __ATOMIC_RELEASE);
        }
        struct timespec ts;
        if (clock_gettime(CLOCK_REALTIME, &ts) == 0) {
            ts.tv_nsec += 25000000L;
            if (ts.tv_nsec >= 1000000000L) {
                ts.tv_sec += 1;
                ts.tv_nsec -= 1000000000L;
            }
            (void)pthread_cond_timedwait(&g_rl_ev_cv, &g_rl_ev_mu, &ts);
        } else {
            (void)pthread_cond_wait(&g_rl_ev_cv, &g_rl_ev_mu);
        }
    }
    return g_rl_ev_kind;
}

static void *bp_rl_worker_main(void *arg) {
    (void)arg;
    if (p_rl_instream != NULL) { *p_rl_instream = stdin; }
    if (p_rl_outstream != NULL) { *p_rl_outstream = stdout; }
    if (p_rl_done != NULL) { *p_rl_done = 0; }
    char *line = p_readline(g_rl_prompt != NULL ? g_rl_prompt : "");
    int interrupted = __atomic_load_n(&g_rl_interrupted, __ATOMIC_ACQUIRE);
    if (interrupted) {
        free(line);
        line = NULL;
    } else if (line != NULL && g_auto_history && line[0] != '\0') {
        int dup = 0;
        if (p_history_length != NULL && *p_history_length > 0) {
            int last_idx = *p_history_length
                + (p_history_base != NULL ? (*p_history_base - 1) : 0);
            bp_hist_entry *prev = p_history_get(last_idx);
            if (prev != NULL && prev->line != NULL
                && strcmp(prev->line, line) == 0) {
                dup = 1;
            }
        }
        if (!dup) { p_add_history(line); }
    }
    pthread_mutex_lock(&g_rl_ev_mu);
    g_rl_result = line;
    g_rl_eof = interrupted ? 2 : ((line == NULL) ? 1 : 0);
    g_rl_ev_kind = BP_REV_DONE;
    pthread_cond_broadcast(&g_rl_ev_cv);
    pthread_mutex_unlock(&g_rl_ev_mu);
    return NULL;
}

int32_t bp_rl_readline_start(const uint8_t *prompt, size_t plen) {
    if (g_rl_state != 1) { return BP_REV_DONE; }
    pthread_mutex_lock(&g_rl_call_mu);
    free(g_rl_prompt);
    g_rl_prompt = (char *)malloc(plen + 1);
    if (g_rl_prompt != NULL) {
        if (plen > 0 && prompt != NULL) { memcpy(g_rl_prompt, prompt, plen); }
        g_rl_prompt[plen] = '\0';
    }
    g_rl_result = NULL;
    g_rl_eof = 0;
    __atomic_store_n(&g_rl_start_sig_seq, bp_shim_signal_seq(), __ATOMIC_RELEASE);
    __atomic_store_n(&g_rl_cancel, 0, __ATOMIC_RELEASE);
    __atomic_store_n(&g_rl_interrupted, 0, __ATOMIC_RELEASE);
    pthread_mutex_lock(&g_rl_ev_mu);
    g_rl_ev_kind = BP_REV_NONE;
    g_rl_reply_ready = 0;
    pthread_mutex_unlock(&g_rl_ev_mu);

    if (pthread_create(&g_rl_worker, NULL, bp_rl_worker_main, NULL) != 0) {
        g_rl_eof = 1;
        pthread_mutex_unlock(&g_rl_call_mu);
        return BP_REV_DONE;
    }
    g_rl_worker_active = 1;

    pthread_mutex_lock(&g_rl_ev_mu);
    int ev = bp_rl_wait_event_locked();
    pthread_mutex_unlock(&g_rl_ev_mu);
    return (int32_t)ev;
}

int32_t bp_rl_readline_continue(int32_t has_str, const uint8_t *s, size_t slen) {
    free(g_reply_str);
    g_reply_str = NULL;
    g_reply_has_str = has_str ? 1 : 0;
    if (has_str) {
        g_reply_str = (char *)malloc(slen + 1);
        if (g_reply_str != NULL) {
            if (slen > 0 && s != NULL) { memcpy(g_reply_str, s, slen); }
            g_reply_str[slen] = '\0';
        }
    }
    pthread_mutex_lock(&g_rl_ev_mu);
    if (g_rl_ev_kind == BP_REV_SIGNAL && !has_str) {
        uint64_t ev_seq = __atomic_load_n(&g_rl_ev_sig_seq, __ATOMIC_ACQUIRE);
        __atomic_store_n(&g_rl_start_sig_seq, ev_seq, __ATOMIC_RELEASE);
        __atomic_store_n(&g_rl_cancel, 0, __ATOMIC_RELEASE);
    }
    g_rl_ev_kind = BP_REV_NONE;
    g_rl_reply_ready = 1;
    pthread_cond_broadcast(&g_rl_ev_cv);
    int ev = bp_rl_wait_event_locked();
    pthread_mutex_unlock(&g_rl_ev_mu);
    return (int32_t)ev;
}

int32_t bp_rl_ev_complete_info(uint8_t *dst, size_t cap, int32_t *state_out,
    size_t scap) {
    if (state_out != NULL && scap >= 1) { state_out[0] = (int32_t)g_ev_state; }
    if (g_ev_text == NULL) { return 0; }
    return bp_rl_copy_full(g_ev_text, dst, cap);
}

int32_t bp_rl_ev_display_count(int32_t *max_len_out, size_t mcap) {
    if (max_len_out != NULL && mcap >= 1) {
        max_len_out[0] = (int32_t)g_ev_max_len;
    }
    return (int32_t)g_ev_nmatches;
}

int32_t bp_rl_ev_display_item(int32_t idx, uint8_t *dst, size_t cap) {
    if (g_ev_matches == NULL || idx < 0 || idx > g_ev_nmatches
        || g_ev_matches[idx] == NULL) {
        return 0;
    }
    return bp_rl_copy_full(g_ev_matches[idx], dst, cap);
}

/* Joins worker and returns full byte length >= 0, -1 on EOF, or -2 on
 * signal interruption. Caller must follow with bp_rl_readline_finish(). */
int32_t bp_rl_readline_result_len(void) {
    if (g_rl_worker_active) {
        (void)pthread_join(g_rl_worker, NULL);
        g_rl_worker_active = 0;
    }
    if (g_rl_eof == 2) { return -2; }
    if (g_rl_eof != 0 || g_rl_result == NULL) { return -1; }
    size_t n = strlen(g_rl_result);
    if (n > 2147483647u) { n = 2147483647u; }
    return (int32_t)n;
}

/* Returns >=0 line length (copied into dst up to cap), -1 on EOF, -2 on interrupt. */
int32_t bp_rl_readline_finish(uint8_t *dst, size_t cap) {
    if (g_rl_worker_active) {
        (void)pthread_join(g_rl_worker, NULL);
        g_rl_worker_active = 0;
    }
    int32_t res = (g_rl_eof == 2) ? -2 : -1;
    if (g_rl_eof == 0 && g_rl_result != NULL) {
        res = bp_rl_copy_full(g_rl_result, dst, cap);
    }
    free(g_rl_result);
    g_rl_result = NULL;
    free(g_rl_prompt);
    g_rl_prompt = NULL;
    free(g_ev_text);
    g_ev_text = NULL;
    free(g_reply_str);
    g_reply_str = NULL;
    pthread_mutex_unlock(&g_rl_call_mu);
    return res;
}
