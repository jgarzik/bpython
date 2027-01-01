/* MIT-licensed ncursesw / panelw C11 FFI shim for bpython `_curses` and
 * `_curses_panel` modules.
 */
#define _XOPEN_SOURCE 700
#define _XOPEN_SOURCE_EXTENDED 1

#include "curses_ops.h"
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <wchar.h>

#include <ncursesw/curses.h>
#include <ncursesw/panel.h>
#include <ncursesw/term.h>

/* Avoid macro collisions from <term.h> */
#ifdef lines
#undef lines
#endif
#ifdef columns
#undef columns
#endif

static pthread_mutex_t g_curses_mu = PTHREAD_MUTEX_INITIALIZER;
static int bp_curses_started = 0;
static int bp_curses_setupterm_done = 0;

typedef struct {
    const char *name;
    int64_t val;
} bp_curses_const_t;

static const bp_curses_const_t bp_curses_consts[] = {
    { "ERR", (int64_t)ERR },
    { "OK", (int64_t)OK },
    /* Attributes */
    { "A_ALTCHARSET", (int64_t)A_ALTCHARSET },
    { "A_ATTRIBUTES", (int64_t)A_ATTRIBUTES },
    { "A_BLINK", (int64_t)A_BLINK },
    { "A_BOLD", (int64_t)A_BOLD },
    { "A_CHARTEXT", (int64_t)A_CHARTEXT },
    { "A_COLOR", (int64_t)A_COLOR },
    { "A_DIM", (int64_t)A_DIM },
    { "A_HORIZONTAL", (int64_t)A_HORIZONTAL },
    { "A_INVIS", (int64_t)A_INVIS },
    { "A_ITALIC", (int64_t)A_ITALIC },
    { "A_LEFT", (int64_t)A_LEFT },
    { "A_LOW", (int64_t)A_LOW },
    { "A_NORMAL", (int64_t)A_NORMAL },
    { "A_PROTECT", (int64_t)A_PROTECT },
    { "A_REVERSE", (int64_t)A_REVERSE },
    { "A_RIGHT", (int64_t)A_RIGHT },
    { "A_STANDOUT", (int64_t)A_STANDOUT },
    { "A_TOP", (int64_t)A_TOP },
    { "A_UNDERLINE", (int64_t)A_UNDERLINE },
    { "A_VERTICAL", (int64_t)A_VERTICAL },
    /* Colors */
    { "COLOR_BLACK", (int64_t)COLOR_BLACK },
    { "COLOR_RED", (int64_t)COLOR_RED },
    { "COLOR_GREEN", (int64_t)COLOR_GREEN },
    { "COLOR_YELLOW", (int64_t)COLOR_YELLOW },
    { "COLOR_BLUE", (int64_t)COLOR_BLUE },
    { "COLOR_MAGENTA", (int64_t)COLOR_MAGENTA },
    { "COLOR_CYAN", (int64_t)COLOR_CYAN },
    { "COLOR_WHITE", (int64_t)COLOR_WHITE },
    /* Keys */
    { "KEY_MIN", (int64_t)KEY_MIN },
    { "KEY_BREAK", (int64_t)KEY_BREAK },
    { "KEY_DOWN", (int64_t)KEY_DOWN },
    { "KEY_UP", (int64_t)KEY_UP },
    { "KEY_LEFT", (int64_t)KEY_LEFT },
    { "KEY_RIGHT", (int64_t)KEY_RIGHT },
    { "KEY_HOME", (int64_t)KEY_HOME },
    { "KEY_BACKSPACE", (int64_t)KEY_BACKSPACE },
    { "KEY_F0", (int64_t)KEY_F0 },
    { "KEY_DL", (int64_t)KEY_DL },
    { "KEY_IL", (int64_t)KEY_IL },
    { "KEY_DC", (int64_t)KEY_DC },
    { "KEY_IC", (int64_t)KEY_IC },
    { "KEY_EIC", (int64_t)KEY_EIC },
    { "KEY_CLEAR", (int64_t)KEY_CLEAR },
    { "KEY_EOS", (int64_t)KEY_EOS },
    { "KEY_EOL", (int64_t)KEY_EOL },
    { "KEY_SF", (int64_t)KEY_SF },
    { "KEY_SR", (int64_t)KEY_SR },
    { "KEY_NPAGE", (int64_t)KEY_NPAGE },
    { "KEY_PPAGE", (int64_t)KEY_PPAGE },
    { "KEY_STAB", (int64_t)KEY_STAB },
    { "KEY_CTAB", (int64_t)KEY_CTAB },
    { "KEY_CATAB", (int64_t)KEY_CATAB },
    { "KEY_ENTER", (int64_t)KEY_ENTER },
    { "KEY_SRESET", (int64_t)KEY_SRESET },
    { "KEY_RESET", (int64_t)KEY_RESET },
    { "KEY_PRINT", (int64_t)KEY_PRINT },
    { "KEY_LL", (int64_t)KEY_LL },
    { "KEY_A1", (int64_t)KEY_A1 },
    { "KEY_A3", (int64_t)KEY_A3 },
    { "KEY_B2", (int64_t)KEY_B2 },
    { "KEY_C1", (int64_t)KEY_C1 },
    { "KEY_C3", (int64_t)KEY_C3 },
    { "KEY_BTAB", (int64_t)KEY_BTAB },
    { "KEY_BEG", (int64_t)KEY_BEG },
    { "KEY_CANCEL", (int64_t)KEY_CANCEL },
    { "KEY_CLOSE", (int64_t)KEY_CLOSE },
    { "KEY_COMMAND", (int64_t)KEY_COMMAND },
    { "KEY_COPY", (int64_t)KEY_COPY },
    { "KEY_CREATE", (int64_t)KEY_CREATE },
    { "KEY_END", (int64_t)KEY_END },
    { "KEY_EXIT", (int64_t)KEY_EXIT },
    { "KEY_FIND", (int64_t)KEY_FIND },
    { "KEY_HELP", (int64_t)KEY_HELP },
    { "KEY_MARK", (int64_t)KEY_MARK },
    { "KEY_MESSAGE", (int64_t)KEY_MESSAGE },
    { "KEY_MOVE", (int64_t)KEY_MOVE },
    { "KEY_NEXT", (int64_t)KEY_NEXT },
    { "KEY_OPEN", (int64_t)KEY_OPEN },
    { "KEY_OPTIONS", (int64_t)KEY_OPTIONS },
    { "KEY_PREVIOUS", (int64_t)KEY_PREVIOUS },
    { "KEY_REDO", (int64_t)KEY_REDO },
    { "KEY_REFERENCE", (int64_t)KEY_REFERENCE },
    { "KEY_REFRESH", (int64_t)KEY_REFRESH },
    { "KEY_REPLACE", (int64_t)KEY_REPLACE },
    { "KEY_RESTART", (int64_t)KEY_RESTART },
    { "KEY_RESUME", (int64_t)KEY_RESUME },
    { "KEY_SAVE", (int64_t)KEY_SAVE },
    { "KEY_SBEG", (int64_t)KEY_SBEG },
    { "KEY_SCANCEL", (int64_t)KEY_SCANCEL },
    { "KEY_SCOMMAND", (int64_t)KEY_SCOMMAND },
    { "KEY_SCOPY", (int64_t)KEY_SCOPY },
    { "KEY_SCREATE", (int64_t)KEY_SCREATE },
    { "KEY_SDC", (int64_t)KEY_SDC },
    { "KEY_SDL", (int64_t)KEY_SDL },
    { "KEY_SELECT", (int64_t)KEY_SELECT },
    { "KEY_SEND", (int64_t)KEY_SEND },
    { "KEY_SEOL", (int64_t)KEY_SEOL },
    { "KEY_SEXIT", (int64_t)KEY_SEXIT },
    { "KEY_SFIND", (int64_t)KEY_SFIND },
    { "KEY_SHELP", (int64_t)KEY_SHELP },
    { "KEY_SHOME", (int64_t)KEY_SHOME },
    { "KEY_SIC", (int64_t)KEY_SIC },
    { "KEY_SLEFT", (int64_t)KEY_SLEFT },
    { "KEY_SMESSAGE", (int64_t)KEY_SMESSAGE },
    { "KEY_SMOVE", (int64_t)KEY_SMOVE },
    { "KEY_SNEXT", (int64_t)KEY_SNEXT },
    { "KEY_SOPTIONS", (int64_t)KEY_SOPTIONS },
    { "KEY_SPREVIOUS", (int64_t)KEY_SPREVIOUS },
    { "KEY_SPRINT", (int64_t)KEY_SPRINT },
    { "KEY_SREDO", (int64_t)KEY_SREDO },
    { "KEY_SREPLACE", (int64_t)KEY_SREPLACE },
    { "KEY_SRIGHT", (int64_t)KEY_SRIGHT },
    { "KEY_SRSUME", (int64_t)KEY_SRSUME },
    { "KEY_SSAVE", (int64_t)KEY_SSAVE },
    { "KEY_SSUSPEND", (int64_t)KEY_SSUSPEND },
    { "KEY_SUNDO", (int64_t)KEY_SUNDO },
    { "KEY_SUSPEND", (int64_t)KEY_SUSPEND },
    { "KEY_UNDO", (int64_t)KEY_UNDO },
    { "KEY_MOUSE", (int64_t)KEY_MOUSE },
    { "KEY_RESIZE", (int64_t)KEY_RESIZE },
    { "KEY_MAX", (int64_t)KEY_MAX },
    /* Mouse masks */
    { "BUTTON1_PRESSED", (int64_t)BUTTON1_PRESSED },
    { "BUTTON1_RELEASED", (int64_t)BUTTON1_RELEASED },
    { "BUTTON1_CLICKED", (int64_t)BUTTON1_CLICKED },
    { "BUTTON1_DOUBLE_CLICKED", (int64_t)BUTTON1_DOUBLE_CLICKED },
    { "BUTTON1_TRIPLE_CLICKED", (int64_t)BUTTON1_TRIPLE_CLICKED },
    { "BUTTON2_PRESSED", (int64_t)BUTTON2_PRESSED },
    { "BUTTON2_RELEASED", (int64_t)BUTTON2_RELEASED },
    { "BUTTON2_CLICKED", (int64_t)BUTTON2_CLICKED },
    { "BUTTON2_DOUBLE_CLICKED", (int64_t)BUTTON2_DOUBLE_CLICKED },
    { "BUTTON2_TRIPLE_CLICKED", (int64_t)BUTTON2_TRIPLE_CLICKED },
    { "BUTTON3_PRESSED", (int64_t)BUTTON3_PRESSED },
    { "BUTTON3_RELEASED", (int64_t)BUTTON3_RELEASED },
    { "BUTTON3_CLICKED", (int64_t)BUTTON3_CLICKED },
    { "BUTTON3_DOUBLE_CLICKED", (int64_t)BUTTON3_DOUBLE_CLICKED },
    { "BUTTON3_TRIPLE_CLICKED", (int64_t)BUTTON3_TRIPLE_CLICKED },
    { "BUTTON4_PRESSED", (int64_t)BUTTON4_PRESSED },
    { "BUTTON4_RELEASED", (int64_t)BUTTON4_RELEASED },
    { "BUTTON4_CLICKED", (int64_t)BUTTON4_CLICKED },
    { "BUTTON4_DOUBLE_CLICKED", (int64_t)BUTTON4_DOUBLE_CLICKED },
    { "BUTTON4_TRIPLE_CLICKED", (int64_t)BUTTON4_TRIPLE_CLICKED },
#ifdef BUTTON5_PRESSED
    { "BUTTON5_PRESSED", (int64_t)BUTTON5_PRESSED },
    { "BUTTON5_RELEASED", (int64_t)BUTTON5_RELEASED },
    { "BUTTON5_CLICKED", (int64_t)BUTTON5_CLICKED },
    { "BUTTON5_DOUBLE_CLICKED", (int64_t)BUTTON5_DOUBLE_CLICKED },
    { "BUTTON5_TRIPLE_CLICKED", (int64_t)BUTTON5_TRIPLE_CLICKED },
#endif
    { "BUTTON_SHIFT", (int64_t)BUTTON_SHIFT },
    { "BUTTON_CTRL", (int64_t)BUTTON_CTRL },
    { "BUTTON_ALT", (int64_t)BUTTON_ALT },
    { "ALL_MOUSE_EVENTS", (int64_t)ALL_MOUSE_EVENTS },
    { "REPORT_MOUSE_POSITION", (int64_t)REPORT_MOUSE_POSITION },
};

int32_t bp_curses_const_count(void) {
    return (int32_t)(sizeof(bp_curses_consts) / sizeof(bp_curses_consts[0]));
}

int32_t bp_curses_const_get(int32_t idx, uint8_t *name_buf, size_t cap,
                            int64_t *val_out, size_t val_n) {
    int32_t cnt = bp_curses_const_count();
    if (idx < 0 || idx >= cnt || val_n < 1) return -1;
    const char *nm = bp_curses_consts[idx].name;
    size_t len = strlen(nm);
    if (len >= cap) return -1;
    memcpy(name_buf, nm, len);
    val_out[0] = bp_curses_consts[idx].val;
    return (int32_t)len;
}

void bp_curses_ncurses_version(int32_t *out3, size_t out3_n) {
    if (out3_n < 3) return;
#ifdef NCURSES_VERSION_MAJOR
    out3[0] = NCURSES_VERSION_MAJOR;
    out3[1] = NCURSES_VERSION_MINOR;
    out3[2] = NCURSES_VERSION_PATCH;
#else
    out3[0] = 6;
    out3[1] = 0;
    out3[2] = 0;
#endif
}

int32_t bp_curses_is_started(void) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t r = bp_curses_started;
    pthread_mutex_unlock(&g_curses_mu);
    return r;
}
int32_t bp_curses_is_setupterm(void) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t r = bp_curses_started || bp_curses_setupterm_done;
    pthread_mutex_unlock(&g_curses_mu);
    return r;
}

int32_t bp_curses_lines(void) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t r = LINES;
    pthread_mutex_unlock(&g_curses_mu);
    return r;
}
int32_t bp_curses_cols(void) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t r = COLS;
    pthread_mutex_unlock(&g_curses_mu);
    return r;
}
int32_t bp_curses_colors(void) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t r = COLORS;
    pthread_mutex_unlock(&g_curses_mu);
    return r;
}
int32_t bp_curses_color_pairs(void) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t r = COLOR_PAIRS;
    pthread_mutex_unlock(&g_curses_mu);
    return r;
}

int64_t bp_curses_acs(int32_t which) {
    pthread_mutex_lock(&g_curses_mu);
    int64_t r = 0;
    switch (which) {
    case 0: r = (int64_t)ACS_ULCORNER; break;
    case 1: r = (int64_t)ACS_LLCORNER; break;
    case 2: r = (int64_t)ACS_URCORNER; break;
    case 3: r = (int64_t)ACS_LRCORNER; break;
    case 4: r = (int64_t)ACS_LTEE; break;
    case 5: r = (int64_t)ACS_RTEE; break;
    case 6: r = (int64_t)ACS_BTEE; break;
    case 7: r = (int64_t)ACS_TTEE; break;
    case 8: r = (int64_t)ACS_HLINE; break;
    case 9: r = (int64_t)ACS_VLINE; break;
    case 10: r = (int64_t)ACS_PLUS; break;
    case 11: r = (int64_t)ACS_S1; break;
    case 12: r = (int64_t)ACS_S9; break;
    case 13: r = (int64_t)ACS_DIAMOND; break;
    case 14: r = (int64_t)ACS_CKBOARD; break;
    case 15: r = (int64_t)ACS_DEGREE; break;
    case 16: r = (int64_t)ACS_PLMINUS; break;
    case 17: r = (int64_t)ACS_BULLET; break;
    case 18: r = (int64_t)ACS_LARROW; break;
    case 19: r = (int64_t)ACS_RARROW; break;
    case 20: r = (int64_t)ACS_DARROW; break;
    case 21: r = (int64_t)ACS_UARROW; break;
    case 22: r = (int64_t)ACS_BOARD; break;
    case 23: r = (int64_t)ACS_LANTERN; break;
    case 24: r = (int64_t)ACS_BLOCK; break;
    default: r = 0; break;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return r;
}

uint64_t bp_curses_initscr(void) {
    pthread_mutex_lock(&g_curses_mu);
    WINDOW *w = initscr();
    if (w != NULL) {
        bp_curses_started = 1;
        bp_curses_setupterm_done = 1;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return (uint64_t)(uintptr_t)w;
}

int32_t bp_curses_endwin(void) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = bp_curses_started ? (int32_t)endwin() : -2;
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_isendwin(void) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = bp_curses_started ? (isendwin() ? 1 : 0) : -2;
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_setupterm(const uint8_t *term, size_t term_len,
                            int32_t has_term, int32_t fd) {
    (void)term_len;
    pthread_mutex_lock(&g_curses_mu);
    int errret = 0;
    int rc = setupterm(has_term ? (const char *)term : NULL, fd, &errret);
    if (rc == OK) {
        bp_curses_setupterm_done = 1;
        pthread_mutex_unlock(&g_curses_mu);
        return 0;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return errret == 0 ? -10 : (errret < 0 ? -11 : -12);
}

int32_t bp_curses_simple(int32_t op, int32_t arg1) {
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) {
        pthread_mutex_unlock(&g_curses_mu);
        return -2;
    }
    if (op == BP_CURSES_NAP_MILLISECONDS) {
        pthread_mutex_unlock(&g_curses_mu);
        return napms(arg1);
    }
    if (op == BP_CURSES_DELAY_OUTPUT) {
        pthread_mutex_unlock(&g_curses_mu);
        return delay_output(arg1);
    }
    int32_t rc;
    switch (op) {
    case BP_CURSES_DO_UPDATE: rc = doupdate(); break;
    case BP_CURSES_CBREAK: rc = cbreak(); break;
    case BP_CURSES_NO_CBREAK: rc = nocbreak(); break;
    case BP_CURSES_ECHO: rc = echo(); break;
    case BP_CURSES_NO_ECHO: rc = noecho(); break;
    case BP_CURSES_RAW: rc = raw(); break;
    case BP_CURSES_NO_RAW: rc = noraw(); break;
    case BP_CURSES_NEWLINE: rc = nl(); break;
    case BP_CURSES_NO_NEWLINE: rc = nonl(); break;
    case BP_CURSES_START_COLOR: rc = start_color(); break;
    case BP_CURSES_USE_DEFAULT_COLORS: rc = use_default_colors(); break;
    case BP_CURSES_BEEP: rc = beep(); break;
    case BP_CURSES_FLASH: rc = flash(); break;
    case BP_CURSES_FLUSH_INPUT: rc = flushinp(); break;
    case BP_CURSES_DEFINE_PROGRAM_MODE: rc = def_prog_mode(); break;
    case BP_CURSES_DEFINE_SHELL_MODE: rc = def_shell_mode(); break;
    case BP_CURSES_RESET_PROGRAM_MODE: rc = reset_prog_mode(); break;
    case BP_CURSES_RESET_SHELL_MODE: rc = reset_shell_mode(); break;
    case BP_CURSES_SAVE_TTY: rc = savetty(); break;
    case BP_CURSES_RESET_TTY: rc = resetty(); break;
    case BP_CURSES_BAUD_RATE: rc = baudrate(); break;
    case BP_CURSES_HAS_COLORS: rc = has_colors() ? 1 : 0; break;
    case BP_CURSES_CAN_CHANGE_COLOR: rc = can_change_color() ? 1 : 0; break;
    case BP_CURSES_HAS_INSERT_CHARACTER: rc = has_ic() ? 1 : 0; break;
    case BP_CURSES_HAS_INSERT_LINE: rc = has_il() ? 1 : 0; break;
    case BP_CURSES_HAS_KEY: rc = has_key(arg1) ? 1 : 0; break;
    case BP_CURSES_CURSOR_SET: rc = curs_set(arg1); break;
    case BP_CURSES_HALF_DELAY: rc = halfdelay(arg1); break;
    case BP_CURSES_UNGET_CHARACTER: rc = ungetch(arg1); break;
    case BP_CURSES_TYPEAHEAD: rc = typeahead(arg1); break;
    case BP_CURSES_INTERRUPT_FLUSH:
        rc = intrflush(stdscr, arg1 ? TRUE : FALSE); break;
    case BP_CURSES_META: rc = meta(stdscr, arg1 ? TRUE : FALSE); break;
    case BP_CURSES_TERM_ATTRIBUTES: rc = (int32_t)termattrs(); break;
    case BP_CURSES_ERASE_CHARACTER:
        rc = (int32_t)(unsigned char)erasechar(); break;
    case BP_CURSES_KILL_CHARACTER:
        rc = (int32_t)(unsigned char)killchar(); break;
    case BP_CURSES_QUEUE_FLUSH: qiflush(); rc = OK; break;
    case BP_CURSES_NO_QUEUE_FLUSH: noqiflush(); rc = OK; break;
    case BP_CURSES_MOUSE_INTERVAL: rc = mouseinterval(arg1); break;
    case BP_CURSES_GET_ESCAPE_DELAY: rc = get_escdelay(); break;
    case BP_CURSES_SET_ESCAPE_DELAY: rc = set_escdelay(arg1); break;
    case BP_CURSES_GET_TAB_SIZE: rc = TABSIZE; break;
    case BP_CURSES_SET_TAB_SIZE: rc = set_tabsize(arg1); break;
    case BP_CURSES_USE_LEGACY_CODING: rc = use_legacy_coding(arg1); break;
#ifdef NCURSES_EXT_COLORS
    case BP_CURSES_EXTENDED_COLORS: rc = 1; break;
#else
    case BP_CURSES_EXTENDED_COLORS: rc = 0; break;
#endif
    default: rc = ERR; break;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

void bp_curses_pre_op(int32_t op, int32_t arg1) {
    pthread_mutex_lock(&g_curses_mu);
    switch (op) {
    case 0: use_env(arg1 ? TRUE : FALSE); break;
    case 1: filter(); break;
    case 2: nofilter(); break;
    default: break;
    }
    pthread_mutex_unlock(&g_curses_mu);
}

int32_t bp_curses_init_pair(int32_t pair, int32_t fg, int32_t bg) {
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
#ifdef NCURSES_EXT_COLORS
    int32_t rc = init_extended_pair(pair, fg, bg);
#else
    int32_t rc = init_pair((short)pair, (short)fg, (short)bg);
#endif
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_init_color(int32_t color, int32_t r, int32_t g, int32_t b) {
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
#ifdef NCURSES_EXT_COLORS
    int32_t rc = init_extended_color(color, r, g, b);
#else
    int32_t rc = init_color((short)color, (short)r, (short)g, (short)b);
#endif
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_assume_default_colors(int32_t fg, int32_t bg) {
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
    int32_t rc = assume_default_colors(fg, bg);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_pair_content(int32_t pair, int32_t *out2, size_t out2_n) {
    if (out2_n < 2) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
#ifdef NCURSES_EXT_COLORS
    int fg = 0, bg = 0;
    int rc = extended_pair_content(pair, &fg, &bg);
    out2[0] = (int32_t)fg;
    out2[1] = (int32_t)bg;
#else
    short sfg = 0, sbg = 0;
    int rc = pair_content((short)pair, &sfg, &sbg);
    out2[0] = (int32_t)sfg;
    out2[1] = (int32_t)sbg;
#endif
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_color_content(int32_t color, int32_t *out3, size_t out3_n) {
    if (out3_n < 3) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
#ifdef NCURSES_EXT_COLORS
    int r = 0, g = 0, b = 0;
    int rc = extended_color_content(color, &r, &g, &b);
    out3[0] = (int32_t)r;
    out3[1] = (int32_t)g;
    out3[2] = (int32_t)b;
#else
    short sr = 0, sg = 0, sb = 0;
    int rc = color_content((short)color, &sr, &sg, &sb);
    out3[0] = (int32_t)sr;
    out3[1] = (int32_t)sg;
    out3[2] = (int32_t)sb;
#endif
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int64_t bp_curses_termattrs(void) {
    pthread_mutex_lock(&g_curses_mu);
    int64_t rc = bp_curses_started ? (int64_t)(unsigned long)termattrs() : -2;
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int64_t bp_curses_color_pair(int32_t n) { return (int64_t)COLOR_PAIR(n); }
int32_t bp_curses_pair_number(int64_t attr) {
    return (int32_t)PAIR_NUMBER((attr_t)attr);
}

int32_t bp_curses_resizeterm(int32_t nlines, int32_t ncols) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = bp_curses_started ? resizeterm(nlines, ncols) : -2;
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_resize_term(int32_t nlines, int32_t ncols) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = bp_curses_started ? resize_term(nlines, ncols) : -2;
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_is_term_resized(int32_t nlines, int32_t ncols) {
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = bp_curses_started
        ? (is_term_resized(nlines, ncols) ? 1 : 0) : -2;
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_getsyx(int32_t *out2, size_t out2_n) {
    if (out2_n < 2) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
    int gy = 0, gx = 0;
    getsyx(gy, gx);
    out2[0] = gy;
    out2[1] = gx;
    pthread_mutex_unlock(&g_curses_mu);
    return OK;
}

int32_t bp_curses_setsyx(int32_t y, int32_t x) {
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
    setsyx(y, x);
    pthread_mutex_unlock(&g_curses_mu);
    return OK;
}

int32_t bp_curses_str_query(int32_t op, int32_t arg1, uint8_t *buf,
                            size_t cap) {
    pthread_mutex_lock(&g_curses_mu);
    const char *s = NULL;
    switch (op) {
    case 0:
        if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
        s = longname();
        break;
    case 1:
        if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
        s = termname();
        break;
    case 2:
        s = keyname(arg1);
        break;
    case 3:
        s = unctrl((chtype)arg1);
        break;
    default:
        pthread_mutex_unlock(&g_curses_mu);
        return -1;
    }
    if (s == NULL) { pthread_mutex_unlock(&g_curses_mu); return -1; }
    size_t len = strlen(s);
    if (len > cap) len = cap;
    memcpy(buf, s, len);
    pthread_mutex_unlock(&g_curses_mu);
    return (int32_t)len;
}

int32_t bp_curses_tigetflag(const uint8_t *capname, size_t cap_len) {
    (void)cap_len;
    pthread_mutex_lock(&g_curses_mu);
    if (!(bp_curses_started || bp_curses_setupterm_done)) {
        pthread_mutex_unlock(&g_curses_mu);
        return -2;
    }
    int32_t rc = tigetflag((const char *)capname);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_tigetnum(const uint8_t *capname, size_t cap_len) {
    (void)cap_len;
    pthread_mutex_lock(&g_curses_mu);
    if (!(bp_curses_started || bp_curses_setupterm_done)) {
        pthread_mutex_unlock(&g_curses_mu);
        return -2;
    }
    int32_t rc = tigetnum((const char *)capname);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_tigetstr(const uint8_t *capname, size_t cap_len, uint8_t *buf,
                           size_t cap) {
    (void)cap_len;
    pthread_mutex_lock(&g_curses_mu);
    if (!(bp_curses_started || bp_curses_setupterm_done)) {
        pthread_mutex_unlock(&g_curses_mu);
        return -2;
    }
    char *s = tigetstr((const char *)capname);
    if (s == NULL || s == (char *)-1) {
        pthread_mutex_unlock(&g_curses_mu);
        return -1;
    }
    size_t len = strlen(s);
    if (len > cap) len = cap;
    memcpy(buf, s, len);
    pthread_mutex_unlock(&g_curses_mu);
    return (int32_t)len;
}

int32_t bp_curses_tparm(const uint8_t *fmt, size_t fmt_len, int64_t p1,
                        int64_t p2, int64_t p3, int64_t p4, int64_t p5,
                        int64_t p6, int64_t p7, int64_t p8, int64_t p9,
                        uint8_t *buf, size_t cap) {
    (void)fmt_len;
    pthread_mutex_lock(&g_curses_mu);
    if (!(bp_curses_started || bp_curses_setupterm_done)) {
        pthread_mutex_unlock(&g_curses_mu);
        return -2;
    }
    char *s = tparm((const char *)fmt, (long)p1, (long)p2, (long)p3, (long)p4,
                    (long)p5, (long)p6, (long)p7, (long)p8, (long)p9);
    if (s == NULL) {
        pthread_mutex_unlock(&g_curses_mu);
        return -1;
    }
    size_t len = strlen(s);
    if (len > cap) len = cap;
    memcpy(buf, s, len);
    pthread_mutex_unlock(&g_curses_mu);
    return (int32_t)len;
}

int32_t bp_curses_putp(const uint8_t *str, size_t str_len) {
    (void)str_len;
    pthread_mutex_lock(&g_curses_mu);
    if (!(bp_curses_started || bp_curses_setupterm_done)) {
        pthread_mutex_unlock(&g_curses_mu);
        return -2;
    }
    int32_t rc = putp((const char *)str);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int64_t bp_curses_mousemask(int64_t newmask, int64_t *oldmask, size_t old_n) {
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
    mmask_t oldm = 0;
    mmask_t avail = mousemask((mmask_t)newmask, &oldm);
    if (old_n >= 1) oldmask[0] = (int64_t)oldm;
    pthread_mutex_unlock(&g_curses_mu);
    return (int64_t)avail;
}

int32_t bp_curses_getmouse(int64_t *out5, size_t out5_n) {
    if (out5_n < 5) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
    MEVENT ev;
    int rc = getmouse(&ev);
    if (rc == OK) {
        out5[0] = (int64_t)ev.id;
        out5[1] = (int64_t)ev.x;
        out5[2] = (int64_t)ev.y;
        out5[3] = (int64_t)ev.z;
        out5[4] = (int64_t)ev.bstate;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_ungetmouse(int32_t id, int32_t x, int32_t y, int32_t z,
                             int64_t bstate) {
    pthread_mutex_lock(&g_curses_mu);
    if (!bp_curses_started) { pthread_mutex_unlock(&g_curses_mu); return -2; }
    MEVENT ev;
    ev.id = (short)id;
    ev.x = x;
    ev.y = y;
    ev.z = z;
    ev.bstate = (mmask_t)bstate;
    int32_t rc = ungetmouse(&ev);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

/* ---- Window operations ------------------------------------------------- */

uint64_t bp_curses_newwin(int32_t nlines, int32_t ncols, int32_t by,
                          int32_t bx) {
    pthread_mutex_lock(&g_curses_mu);
    WINDOW *w = bp_curses_started ? newwin(nlines, ncols, by, bx) : NULL;
    pthread_mutex_unlock(&g_curses_mu);
    return (uint64_t)(uintptr_t)w;
}

uint64_t bp_curses_newpad(int32_t nlines, int32_t ncols) {
    pthread_mutex_lock(&g_curses_mu);
    WINDOW *w = bp_curses_started ? newpad(nlines, ncols) : NULL;
    pthread_mutex_unlock(&g_curses_mu);
    return (uint64_t)(uintptr_t)w;
}

int32_t bp_curses_delwin(uint64_t win) {
    if (win == 0) return OK;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = delwin((WINDOW *)(uintptr_t)win);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

/* putwin/getwin take a FILE*; dup the Python file's fd so closing the
   FILE* here does not close the Python file object. */
int32_t bp_curses_putwin(uint64_t win, int32_t fd) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || fd < 0) return ERR;
    int dfd = dup((int)fd);
    if (dfd < 0) return ERR;
    FILE *f = fdopen(dfd, "w");
    if (f == NULL) { close(dfd); return ERR; }
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = putwin(w, f);
    pthread_mutex_unlock(&g_curses_mu);
    fclose(f);
    return rc;
}

uint64_t bp_curses_getwin(int32_t fd) {
    if (fd < 0) return 0;
    int dfd = dup((int)fd);
    if (dfd < 0) return 0;
    FILE *f = fdopen(dfd, "r");
    if (f == NULL) { close(dfd); return 0; }
    pthread_mutex_lock(&g_curses_mu);
    WINDOW *w = getwin(f);
    pthread_mutex_unlock(&g_curses_mu);
    fclose(f);
    return (uint64_t)(uintptr_t)w;
}

uint64_t bp_curses_subwin(uint64_t win, int32_t kind, int32_t nlines,
                          int32_t ncols, int32_t by, int32_t bx) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return 0;
    pthread_mutex_lock(&g_curses_mu);
    WINDOW *sub = NULL;
    if (kind == 0) sub = subwin(w, nlines, ncols, by, bx);
    else if (kind == 1) sub = derwin(w, nlines, ncols, by, bx);
    else sub = subpad(w, nlines, ncols, by, bx);
    pthread_mutex_unlock(&g_curses_mu);
    return (uint64_t)(uintptr_t)sub;
}

int32_t bp_curses_win_op(uint64_t win, int32_t op, int32_t a1, int32_t a2) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    /* Blocking input ops release the curses lock (like CPython's GIL). */
    if (op == 40) return wgetch(w);
    if (op == 42) return mvwgetch(w, a1, a2);
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc;
    switch (op) {
    case 0: rc = wrefresh(w); break;
    case 1: rc = wnoutrefresh(w); break;
    case 2: rc = wclear(w); break;
    case 3: rc = werase(w); break;
    case 4: rc = wclrtoeol(w); break;
    case 5: rc = wclrtobot(w); break;
    case 6: rc = wmove(w, a1, a2); break;
    case 7: rc = mvwin(w, a1, a2); break;
    case 8: rc = mvderwin(w, a1, a2); break;
    case 9: rc = wresize(w, a1, a2); break;
    case 10: rc = keypad(w, a1 ? TRUE : FALSE); break;
    case 11: rc = nodelay(w, a1 ? TRUE : FALSE); break;
    case 12: rc = notimeout(w, a1 ? TRUE : FALSE); break;
    case 13: wtimeout(w, a1); rc = OK; break;
    case 14: rc = scrollok(w, a1 ? TRUE : FALSE); break;
    case 15: rc = idlok(w, a1 ? TRUE : FALSE); break;
    case 16: idcok(w, a1 ? TRUE : FALSE); rc = OK; break;
    case 17: immedok(w, a1 ? TRUE : FALSE); rc = OK; break;
    case 18: rc = leaveok(w, a1 ? TRUE : FALSE); break;
    case 19: rc = clearok(w, a1 ? TRUE : FALSE); break;
    case 20: rc = syncok(w, a1 ? TRUE : FALSE); break;
    case 21: rc = wscrl(w, a1); break;
    case 22: rc = wsetscrreg(w, a1, a2); break;
    case 23: rc = wdelch(w); break;
    case 24: rc = wdeleteln(w); break;
    case 25: rc = winsertln(w); break;
    case 26: rc = winsdelln(w, a1); break;
    case 27: rc = wstandout(w); break;
    case 28: rc = wstandend(w); break;
    case 29: rc = touchwin(w); break;
    case 30: rc = untouchwin(w); break;
    case 31: rc = wtouchln(w, a1, a2, 1); break;
    case 43: rc = wtouchln(w, a1, a2, 0); break;
    case 32: rc = redrawwin(w); break;
    case 33: rc = wredrawln(w, a1, a2); break;
    case 34: wsyncup(w); rc = OK; break;
    case 35: wsyncdown(w); rc = OK; break;
    case 36: wcursyncup(w); rc = OK; break;
    case 37: rc = is_wintouched(w) ? 1 : 0; break;
    case 38: rc = is_linetouched(w, a1) ? 1 : 0; break;
    case 39: rc = wenclose(w, a1, a2) ? 1 : 0; break;
    case 41: rc = mvwdelch(w, a1, a2); break;
    default: rc = ERR; break;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_getyx(uint64_t win, int32_t kind, int32_t *out2,
                            size_t out2_n) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || out2_n < 2) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int gy = 0, gx = 0;
    if (kind == 0) getyx(w, gy, gx);
    else if (kind == 1) getmaxyx(w, gy, gx);
    else if (kind == 2) getbegyx(w, gy, gx);
    else getparyx(w, gy, gx);
    out2[0] = gy;
    out2[1] = gx;
    pthread_mutex_unlock(&g_curses_mu);
    return OK;
}

int32_t bp_curses_win_attr(uint64_t win, int32_t op, int64_t attr) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc;
    switch (op) {
    case 0: rc = wattron(w, (int)attr); break;
    case 1: rc = wattroff(w, (int)attr); break;
    case 2: rc = wattrset(w, (int)attr); break;
    case 3: rc = wbkgd(w, (chtype)attr); break;
    case 4: wbkgdset(w, (chtype)attr); rc = OK; break;
    default: rc = ERR; break;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int64_t bp_curses_win_getbkgd(uint64_t win) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return 0;
    pthread_mutex_lock(&g_curses_mu);
    int64_t r = (int64_t)getbkgd(w);
    pthread_mutex_unlock(&g_curses_mu);
    return r;
}

static int bp_make_cchar(int32_t is_wide, int64_t val, int64_t attr,
                         cchar_t *out) {
    wchar_t wch[2];
    wch[1] = L'\0';
    attr_t a;
    int pair;
    if (is_wide) {
        wch[0] = (wchar_t)(uint32_t)val;
        pair = PAIR_NUMBER((attr_t)attr);
        a = (attr_t)(attr & ~A_COLOR);
    } else {
        chtype comb = (chtype)(val | attr);
        wch[0] = (wchar_t)(comb & A_CHARTEXT);
        pair = PAIR_NUMBER((attr_t)comb);
        a = (attr_t)(comb & (A_ATTRIBUTES & ~A_COLOR));
    }
#ifdef NCURSES_EXT_COLORS
    return setcchar(out, wch, a, (short)pair, &pair);
#else
    return setcchar(out, wch, a, (short)pair, NULL);
#endif
}

int32_t bp_curses_win_bkgrnd(uint64_t win, int32_t op, uint32_t cp,
                             int64_t attr) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    cchar_t cch;
    int32_t rc = ERR;
    if (bp_make_cchar(1, (int64_t)cp, attr, &cch) != ERR) {
        if (op == 3) rc = wbkgrnd(w, &cch);
        else if (op == 4) { wbkgrndset(w, &cch); rc = OK; }
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_addch(uint64_t win, int32_t has_yx, int32_t y, int32_t x,
                            int64_t ch, int32_t op) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc;
    if (op == 0) {
        rc = has_yx ? mvwaddch(w, y, x, (chtype)ch) : waddch(w, (chtype)ch);
    } else if (op == 1) {
        rc = has_yx ? mvwinsch(w, y, x, (chtype)ch) : winsch(w, (chtype)ch);
    } else {
        rc = (has_yx && wmove(w, y, x) == ERR) ? ERR : wechochar(w, (chtype)ch);
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_addwch(uint64_t win, int32_t has_yx, int32_t y,
                             int32_t x, uint32_t cp, int64_t attr,
                             int32_t op) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    cchar_t cch;
    int32_t rc = ERR;
    if (bp_make_cchar(1, (int64_t)cp, attr, &cch) != ERR) {
        if (op == 0) {
            rc = has_yx ? mvwadd_wch(w, y, x, &cch) : wadd_wch(w, &cch);
        } else if (op == 1) {
            rc = has_yx ? mvwins_wch(w, y, x, &cch) : wins_wch(w, &cch);
        } else {
            rc = (has_yx && wmove(w, y, x) == ERR) ? ERR : wecho_wchar(w, &cch);
        }
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_addstr(uint64_t win, int32_t has_yx, int32_t y, int32_t x,
                             const uint8_t *s, size_t s_len, int32_t n,
                             int32_t has_attr, int64_t attr, int32_t is_ins) {
    (void)s_len;
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    attr_t old_attr = 0;
    short old_pair = 0;
    if (has_attr) {
        wattr_get(w, &old_attr, &old_pair, NULL);
        wattrset(w, (int)attr);
    }
    int rc;
    if (is_ins) {
        rc = has_yx ? mvwinsnstr(w, y, x, (const char *)s, n)
                    : winsnstr(w, (const char *)s, n);
    } else {
        rc = has_yx ? mvwaddnstr(w, y, x, (const char *)s, n)
                    : waddnstr(w, (const char *)s, n);
    }
    if (has_attr) {
        wattr_set(w, old_attr, old_pair, NULL);
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_box(uint64_t win, int64_t verch, int64_t horch) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = box(w, (chtype)verch, (chtype)horch);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_box_w(uint64_t win, int32_t vw, int64_t v, int32_t hw,
                            int64_t h) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    cchar_t cv, ch;
    const cchar_t *vp = NULL;
    const cchar_t *hp = NULL;
    int32_t rc = ERR;
    if ((!vw && v == 0) || bp_make_cchar(vw, v, 0, &cv) != ERR) {
        if (vw || v != 0) vp = &cv;
        if ((!hw && h == 0) || bp_make_cchar(hw, h, 0, &ch) != ERR) {
            if (hw || h != 0) hp = &ch;
            rc = box_set(w, vp, hp);
        }
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_border(uint64_t win, int64_t ls, int64_t rs, int64_t ts,
                             int64_t bs, int64_t tl, int64_t tr, int64_t bl,
                             int64_t br) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = wborder(w, (chtype)ls, (chtype)rs, (chtype)ts, (chtype)bs,
                         (chtype)tl, (chtype)tr, (chtype)bl, (chtype)br);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_border_w(uint64_t win, const int32_t *wflags,
                               size_t wcap, const int64_t *vals, size_t vcap) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || wcap < 8 || vcap < 8) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    cchar_t cs[8];
    const cchar_t *ps[8];
    int ok = 1;
    for (int i = 0; i < 8; i++) {
        if (wflags[i] || vals[i] != 0) {
            if (bp_make_cchar(wflags[i], vals[i], 0, &cs[i]) == ERR) {
                ok = 0;
                break;
            }
            ps[i] = &cs[i];
        } else {
            ps[i] = NULL;
        }
    }
    int32_t rc = ok ? wborder_set(w, ps[0], ps[1], ps[2], ps[3], ps[4], ps[5],
                                  ps[6], ps[7])
                    : ERR;
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_line(uint64_t win, int32_t is_v, int32_t has_yx,
                           int32_t y, int32_t x, int64_t ch, int32_t n) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc;
    if (is_v) {
        rc = has_yx ? mvwvline(w, y, x, (chtype)ch, n)
                    : wvline(w, (chtype)ch, n);
    } else {
        rc = has_yx ? mvwhline(w, y, x, (chtype)ch, n)
                    : whline(w, (chtype)ch, n);
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_line_w(uint64_t win, int32_t is_v, int32_t has_yx,
                             int32_t y, int32_t x, uint32_t cp, int64_t attr,
                             int32_t n) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    cchar_t cch;
    int32_t rc = ERR;
    if (bp_make_cchar(1, (int64_t)cp, attr, &cch) != ERR) {
        if (is_v) {
            rc = has_yx ? mvwvline_set(w, y, x, &cch, n)
                        : wvline_set(w, &cch, n);
        } else {
            rc = has_yx ? mvwhline_set(w, y, x, &cch, n)
                        : whline_set(w, &cch, n);
        }
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_chgat(uint64_t win, int32_t has_yx, int32_t y, int32_t x,
                            int32_t num, int64_t attr) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    short pair = (short)PAIR_NUMBER((attr_t)attr);
    attr_t a = (attr_t)(attr & ~A_COLOR);
    int32_t rc = has_yx ? mvwchgat(w, y, x, num, a, pair, NULL)
                        : wchgat(w, num, a, pair, NULL);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int64_t bp_curses_win_inch(uint64_t win, int32_t has_yx, int32_t y, int32_t x) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return (int64_t)ERR;
    pthread_mutex_lock(&g_curses_mu);
    int64_t rc = (int64_t)(has_yx ? mvwinch(w, y, x) : winch(w));
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_instr(uint64_t win, int32_t has_yx, int32_t y, int32_t x,
                            int32_t n, uint8_t *buf, size_t cap) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || cap < 2) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int req = (n < 0 || (size_t)n >= cap) ? (int)(cap - 1) : n;
    int rc = has_yx ? mvwinnstr(w, y, x, (char *)buf, req)
                    : winnstr(w, (char *)buf, req);
    pthread_mutex_unlock(&g_curses_mu);
    if (rc == ERR) return ERR;
    return rc;
}

int32_t bp_curses_win_getstr(uint64_t win, int32_t has_yx, int32_t y,
                             int32_t x, int32_t n, uint8_t *buf, size_t cap) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || cap < 2) return ERR;
    int req = (n < 0 || (size_t)n >= cap) ? (int)(cap - 1) : n;
    /* Blocking input: do not hold g_curses_mu across wgetnstr. */
    int rc = has_yx ? mvwgetnstr(w, y, x, (char *)buf, req)
                    : wgetnstr(w, (char *)buf, req);
    if (rc == ERR) return ERR;
    return (int32_t)strlen((const char *)buf);
}

int32_t bp_curses_win_get_wch(uint64_t win, int32_t has_yx, int32_t y,
                              int32_t x, uint32_t *wch_out, size_t out_n) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || out_n < 1) return ERR;
    wint_t wc = 0;
    /* Blocking input: do not hold g_curses_mu across wget_wch. */
    int rc = has_yx ? mvwget_wch(w, y, x, &wc) : wget_wch(w, &wc);
    wch_out[0] = (uint32_t)wc;
    return rc;
}

int32_t bp_curses_win_copy(uint64_t src, uint64_t dst, int32_t is_overwrite,
                           int32_t has_rect, int32_t sminrow, int32_t smincol,
                           int32_t dminrow, int32_t dmincol, int32_t dmaxrow,
                           int32_t dmaxcol) {
    WINDOW *sw = (WINDOW *)(uintptr_t)src;
    WINDOW *dw = (WINDOW *)(uintptr_t)dst;
    if (sw == NULL || dw == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc;
    if (has_rect) {
        rc = copywin(sw, dw, sminrow, smincol, dminrow, dmincol, dmaxrow,
                     dmaxcol, is_overwrite ? 0 : 1);
    } else {
        rc = is_overwrite ? overwrite(sw, dw) : overlay(sw, dw);
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_curses_win_prefresh(uint64_t win, int32_t is_nout, int32_t pminrow,
                               int32_t pmincol, int32_t sminrow,
                               int32_t smincol, int32_t smaxrow,
                               int32_t smaxcol) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = is_nout
               ? pnoutrefresh(w, pminrow, pmincol, sminrow, smincol, smaxrow,
                              smaxcol)
               : prefresh(w, pminrow, pmincol, sminrow, smincol, smaxrow,
                          smaxcol);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

/* ---- Panel operations (`_curses_panel`) -------------------------------- */

uint64_t bp_panel_new(uint64_t win) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return 0;
    pthread_mutex_lock(&g_curses_mu);
    PANEL *p = new_panel(w);
    pthread_mutex_unlock(&g_curses_mu);
    return (uint64_t)(uintptr_t)p;
}

int32_t bp_panel_del(uint64_t pan) {
    if (pan == 0) return OK;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = del_panel((PANEL *)(uintptr_t)pan);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

uint64_t bp_panel_op_ptr(uint64_t pan, int32_t op) {
    PANEL *p = (PANEL *)(uintptr_t)pan;
    pthread_mutex_lock(&g_curses_mu);
    PANEL *r = NULL;
    switch (op) {
    case 0: r = panel_above(p); break;
    case 1: r = panel_below(p); break;
    default: break;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return (uint64_t)(uintptr_t)r;
}

int32_t bp_panel_op(uint64_t pan, int32_t op, int32_t a1, int32_t a2) {
    PANEL *p = (PANEL *)(uintptr_t)pan;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc;
    switch (op) {
    case 0: update_panels(); rc = OK; break;
    case 1: rc = p ? bottom_panel(p) : ERR; break;
    case 2: rc = p ? top_panel(p) : ERR; break;
    case 3: rc = p ? hide_panel(p) : ERR; break;
    case 4: rc = p ? show_panel(p) : ERR; break;
    case 5: rc = p ? (panel_hidden(p) ? 1 : 0) : ERR; break;
    case 6: rc = p ? move_panel(p, a1, a2) : ERR; break;
    default: rc = ERR; break;
    }
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}

int32_t bp_panel_replace(uint64_t pan, uint64_t win) {
    PANEL *p = (PANEL *)(uintptr_t)pan;
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (p == NULL || w == NULL) return ERR;
    pthread_mutex_lock(&g_curses_mu);
    int32_t rc = replace_panel(p, w);
    pthread_mutex_unlock(&g_curses_mu);
    return rc;
}
