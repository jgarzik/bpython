/* MIT-licensed ncursesw / panelw C11 FFI shim for bpython `_curses` and
 * `_curses_panel` modules.
 */
#define _XOPEN_SOURCE 700
#define _XOPEN_SOURCE_EXTENDED 1

#include <errno.h>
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

int32_t bp_curses_is_started(void) { return bp_curses_started; }
int32_t bp_curses_is_setupterm(void) {
    return bp_curses_started || bp_curses_setupterm_done;
}

int32_t bp_curses_lines(void) { return LINES; }
int32_t bp_curses_cols(void) { return COLS; }
int32_t bp_curses_colors(void) { return COLORS; }
int32_t bp_curses_color_pairs(void) { return COLOR_PAIRS; }

int64_t bp_curses_acs(int32_t which) {
    switch (which) {
    case 0: return (int64_t)ACS_ULCORNER;
    case 1: return (int64_t)ACS_LLCORNER;
    case 2: return (int64_t)ACS_URCORNER;
    case 3: return (int64_t)ACS_LRCORNER;
    case 4: return (int64_t)ACS_LTEE;
    case 5: return (int64_t)ACS_RTEE;
    case 6: return (int64_t)ACS_BTEE;
    case 7: return (int64_t)ACS_TTEE;
    case 8: return (int64_t)ACS_HLINE;
    case 9: return (int64_t)ACS_VLINE;
    case 10: return (int64_t)ACS_PLUS;
    case 11: return (int64_t)ACS_S1;
    case 12: return (int64_t)ACS_S9;
    case 13: return (int64_t)ACS_DIAMOND;
    case 14: return (int64_t)ACS_CKBOARD;
    case 15: return (int64_t)ACS_DEGREE;
    case 16: return (int64_t)ACS_PLMINUS;
    case 17: return (int64_t)ACS_BULLET;
    case 18: return (int64_t)ACS_LARROW;
    case 19: return (int64_t)ACS_RARROW;
    case 20: return (int64_t)ACS_DARROW;
    case 21: return (int64_t)ACS_UARROW;
    case 22: return (int64_t)ACS_BOARD;
    case 23: return (int64_t)ACS_LANTERN;
    case 24: return (int64_t)ACS_BLOCK;
    default: return 0;
    }
}

uint64_t bp_curses_initscr(void) {
    WINDOW *w = initscr();
    if (w != NULL) {
        bp_curses_started = 1;
        bp_curses_setupterm_done = 1;
    }
    return (uint64_t)(uintptr_t)w;
}

int32_t bp_curses_endwin(void) {
    if (!bp_curses_started) return -2;
    return endwin();
}

int32_t bp_curses_isendwin(void) {
    if (!bp_curses_started) return -2;
    return isendwin() ? 1 : 0;
}

int32_t bp_curses_setupterm(const uint8_t *term, size_t term_len,
                            int32_t has_term, int32_t fd) {
    (void)term_len;
    int errret = 0;
    int rc = setupterm(has_term ? (const char *)term : NULL, fd, &errret);
    if (rc == OK) {
        bp_curses_setupterm_done = 1;
        return 0;
    }
    return errret == 0 ? -10 : (errret < 0 ? -11 : -12);
}

int32_t bp_curses_simple(int32_t op, int32_t arg1) {
    if (!bp_curses_started) return -2;
    switch (op) {
    case 0: return doupdate();
    case 1: return cbreak();
    case 2: return nocbreak();
    case 3: return echo();
    case 4: return noecho();
    case 5: return raw();
    case 6: return noraw();
    case 7: return nl();
    case 8: return nonl();
    case 9: return start_color();
    case 10: return use_default_colors();
    case 11: return beep();
    case 12: return flash();
    case 13: return flushinp();
    case 14: return def_prog_mode();
    case 15: return def_shell_mode();
    case 16: return reset_prog_mode();
    case 17: return reset_shell_mode();
    case 18: return savetty();
    case 19: return resetty();
    case 20: return baudrate();
    case 21: return has_colors() ? 1 : 0;
    case 22: return can_change_color() ? 1 : 0;
    case 23: return has_ic() ? 1 : 0;
    case 24: return has_il() ? 1 : 0;
    case 25: return has_key(arg1) ? 1 : 0;
    case 26: return curs_set(arg1);
    case 27: return halfdelay(arg1);
    case 28: return napms(arg1);
    case 29: return delay_output(arg1);
    case 30: return ungetch(arg1);
    case 31: return typeahead(arg1);
    case 32: return intrflush(stdscr, arg1 ? TRUE : FALSE);
    case 33: return meta(stdscr, arg1 ? TRUE : FALSE);
    case 34: return (int32_t)termattrs();
    case 35: return (int32_t)(unsigned char)erasechar();
    case 36: return (int32_t)(unsigned char)killchar();
    case 37: qiflush(); return OK;
    case 38: noqiflush(); return OK;
    case 39: return mouseinterval(arg1);
    case 40: return get_escdelay();
    case 41: return set_escdelay(arg1);
    case 42: return TABSIZE;
    case 43: return set_tabsize(arg1);
    case 44: return use_legacy_coding(arg1);
#ifdef NCURSES_EXT_COLORS
    case 45: return 1;
#else
    case 45: return 0;
#endif
    default: return ERR;
    }
}

void bp_curses_pre_op(int32_t op, int32_t arg1) {
    switch (op) {
    case 0: use_env(arg1 ? TRUE : FALSE); break;
    case 1: filter(); break;
    case 2: nofilter(); break;
    default: break;
    }
}

int32_t bp_curses_init_pair(int32_t pair, int32_t fg, int32_t bg) {
    if (!bp_curses_started) return -2;
#ifdef NCURSES_EXT_COLORS
    return init_extended_pair(pair, fg, bg);
#else
    return init_pair((short)pair, (short)fg, (short)bg);
#endif
}

int32_t bp_curses_init_color(int32_t color, int32_t r, int32_t g, int32_t b) {
    if (!bp_curses_started) return -2;
#ifdef NCURSES_EXT_COLORS
    return init_extended_color(color, r, g, b);
#else
    return init_color((short)color, (short)r, (short)g, (short)b);
#endif
}

int32_t bp_curses_assume_default_colors(int32_t fg, int32_t bg) {
    if (!bp_curses_started) return -2;
    return assume_default_colors(fg, bg);
}

int32_t bp_curses_pair_content(int32_t pair, int32_t *out2, size_t out2_n) {
    if (!bp_curses_started) return -2;
    if (out2_n < 2) return ERR;
#ifdef NCURSES_EXT_COLORS
    int fg = 0, bg = 0;
    int rc = extended_pair_content(pair, &fg, &bg);
    out2[0] = (int32_t)fg;
    out2[1] = (int32_t)bg;
    return rc;
#else
    short sfg = 0, sbg = 0;
    int rc = pair_content((short)pair, &sfg, &sbg);
    out2[0] = (int32_t)sfg;
    out2[1] = (int32_t)sbg;
    return rc;
#endif
}

int32_t bp_curses_color_content(int32_t color, int32_t *out3, size_t out3_n) {
    if (!bp_curses_started) return -2;
    if (out3_n < 3) return ERR;
#ifdef NCURSES_EXT_COLORS
    int r = 0, g = 0, b = 0;
    int rc = extended_color_content(color, &r, &g, &b);
    out3[0] = (int32_t)r;
    out3[1] = (int32_t)g;
    out3[2] = (int32_t)b;
    return rc;
#else
    short sr = 0, sg = 0, sb = 0;
    int rc = color_content((short)color, &sr, &sg, &sb);
    out3[0] = (int32_t)sr;
    out3[1] = (int32_t)sg;
    out3[2] = (int32_t)sb;
    return rc;
#endif
}

int64_t bp_curses_termattrs(void) {
    if (!bp_curses_started) return -2;
    return (int64_t)(unsigned long)termattrs();
}

int64_t bp_curses_color_pair(int32_t n) { return (int64_t)COLOR_PAIR(n); }
int32_t bp_curses_pair_number(int64_t attr) {
    return (int32_t)PAIR_NUMBER((attr_t)attr);
}

int32_t bp_curses_resizeterm(int32_t nlines, int32_t ncols) {
    if (!bp_curses_started) return -2;
    return resizeterm(nlines, ncols);
}

int32_t bp_curses_resize_term(int32_t nlines, int32_t ncols) {
    if (!bp_curses_started) return -2;
    return resize_term(nlines, ncols);
}

int32_t bp_curses_is_term_resized(int32_t nlines, int32_t ncols) {
    if (!bp_curses_started) return -2;
    return is_term_resized(nlines, ncols) ? 1 : 0;
}

int32_t bp_curses_getsyx(int32_t *out2, size_t out2_n) {
    if (!bp_curses_started) return -2;
    if (out2_n < 2) return ERR;
    int gy = 0, gx = 0;
    getsyx(gy, gx);
    out2[0] = gy;
    out2[1] = gx;
    return OK;
}

int32_t bp_curses_setsyx(int32_t y, int32_t x) {
    if (!bp_curses_started) return -2;
    setsyx(y, x);
    return OK;
}

int32_t bp_curses_str_query(int32_t op, int32_t arg1, uint8_t *buf,
                            size_t cap) {
    const char *s = NULL;
    switch (op) {
    case 0:
        if (!bp_curses_started) return -2;
        s = longname();
        break;
    case 1:
        if (!bp_curses_started) return -2;
        s = termname();
        break;
    case 2:
        s = keyname(arg1);
        break;
    case 3:
        s = unctrl((chtype)arg1);
        break;
    default:
        return -1;
    }
    if (s == NULL) return -1;
    size_t len = strlen(s);
    if (len > cap) len = cap;
    memcpy(buf, s, len);
    return (int32_t)len;
}

int32_t bp_curses_tigetflag(const uint8_t *capname, size_t cap_len) {
    (void)cap_len;
    if (!bp_curses_is_setupterm()) return -2;
    return tigetflag((const char *)capname);
}

int32_t bp_curses_tigetnum(const uint8_t *capname, size_t cap_len) {
    (void)cap_len;
    if (!bp_curses_is_setupterm()) return -2;
    return tigetnum((const char *)capname);
}

int32_t bp_curses_tigetstr(const uint8_t *capname, size_t cap_len, uint8_t *buf,
                           size_t cap) {
    (void)cap_len;
    if (!bp_curses_is_setupterm()) return -2;
    char *s = tigetstr((const char *)capname);
    if (s == NULL || s == (char *)-1) return -1;
    size_t len = strlen(s);
    if (len > cap) len = cap;
    memcpy(buf, s, len);
    return (int32_t)len;
}

int32_t bp_curses_tparm(const uint8_t *fmt, size_t fmt_len, int64_t p1,
                        int64_t p2, int64_t p3, int64_t p4, int64_t p5,
                        int64_t p6, int64_t p7, int64_t p8, int64_t p9,
                        uint8_t *buf, size_t cap) {
    (void)fmt_len;
    if (!bp_curses_is_setupterm()) return -2;
    char *s = tparm((const char *)fmt, (long)p1, (long)p2, (long)p3, (long)p4,
                    (long)p5, (long)p6, (long)p7, (long)p8, (long)p9);
    if (s == NULL) return -1;
    size_t len = strlen(s);
    if (len > cap) len = cap;
    memcpy(buf, s, len);
    return (int32_t)len;
}

int32_t bp_curses_putp(const uint8_t *str, size_t str_len) {
    (void)str_len;
    if (!bp_curses_is_setupterm()) return -2;
    return putp((const char *)str);
}

int64_t bp_curses_mousemask(int64_t newmask, int64_t *oldmask, size_t old_n) {
    if (!bp_curses_started) return -2;
    mmask_t oldm = 0;
    mmask_t avail = mousemask((mmask_t)newmask, &oldm);
    if (old_n >= 1) oldmask[0] = (int64_t)oldm;
    return (int64_t)avail;
}

int32_t bp_curses_getmouse(int64_t *out5, size_t out5_n) {
    if (!bp_curses_started) return -2;
    if (out5_n < 5) return ERR;
    MEVENT ev;
    int rc = getmouse(&ev);
    if (rc == OK) {
        out5[0] = (int64_t)ev.id;
        out5[1] = (int64_t)ev.x;
        out5[2] = (int64_t)ev.y;
        out5[3] = (int64_t)ev.z;
        out5[4] = (int64_t)ev.bstate;
    }
    return rc;
}

int32_t bp_curses_ungetmouse(int32_t id, int32_t x, int32_t y, int32_t z,
                             int64_t bstate) {
    if (!bp_curses_started) return -2;
    MEVENT ev;
    ev.id = (short)id;
    ev.x = x;
    ev.y = y;
    ev.z = z;
    ev.bstate = (mmask_t)bstate;
    return ungetmouse(&ev);
}

/* ---- Window operations ------------------------------------------------- */

uint64_t bp_curses_newwin(int32_t nlines, int32_t ncols, int32_t by,
                          int32_t bx) {
    if (!bp_curses_started) return 0;
    return (uint64_t)(uintptr_t)newwin(nlines, ncols, by, bx);
}

uint64_t bp_curses_newpad(int32_t nlines, int32_t ncols) {
    if (!bp_curses_started) return 0;
    return (uint64_t)(uintptr_t)newpad(nlines, ncols);
}

int32_t bp_curses_delwin(uint64_t win) {
    if (win == 0) return OK;
    return delwin((WINDOW *)(uintptr_t)win);
}

uint64_t bp_curses_subwin(uint64_t win, int32_t kind, int32_t nlines,
                          int32_t ncols, int32_t by, int32_t bx) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return 0;
    WINDOW *sub = NULL;
    if (kind == 0) sub = subwin(w, nlines, ncols, by, bx);
    else if (kind == 1) sub = derwin(w, nlines, ncols, by, bx);
    else sub = subpad(w, nlines, ncols, by, bx);
    return (uint64_t)(uintptr_t)sub;
}

int32_t bp_curses_win_op(uint64_t win, int32_t op, int32_t a1, int32_t a2) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    switch (op) {
    case 0: return wrefresh(w);
    case 1: return wnoutrefresh(w);
    case 2: return wclear(w);
    case 3: return werase(w);
    case 4: return wclrtoeol(w);
    case 5: return wclrtobot(w);
    case 6: return wmove(w, a1, a2);
    case 7: return mvwin(w, a1, a2);
    case 8: return mvderwin(w, a1, a2);
    case 9: return wresize(w, a1, a2);
    case 10: return keypad(w, a1 ? TRUE : FALSE);
    case 11: return nodelay(w, a1 ? TRUE : FALSE);
    case 12: return notimeout(w, a1 ? TRUE : FALSE);
    case 13: wtimeout(w, a1); return OK;
    case 14: return scrollok(w, a1 ? TRUE : FALSE);
    case 15: return idlok(w, a1 ? TRUE : FALSE);
    case 16: idcok(w, a1 ? TRUE : FALSE); return OK;
    case 17: immedok(w, a1 ? TRUE : FALSE); return OK;
    case 18: return leaveok(w, a1 ? TRUE : FALSE);
    case 19: return clearok(w, a1 ? TRUE : FALSE);
    case 20: return syncok(w, a1 ? TRUE : FALSE);
    case 21: return wscrl(w, a1);
    case 22: return wsetscrreg(w, a1, a2);
    case 23: return wdelch(w);
    case 24: return wdeleteln(w);
    case 25: return winsertln(w);
    case 26: return winsdelln(w, a1);
    case 27: return wstandout(w);
    case 28: return wstandend(w);
    case 29: return touchwin(w);
    case 30: return untouchwin(w);
    case 31: return wtouchln(w, a1, a2, 1);
    case 43: return wtouchln(w, a1, a2, 0);
    case 32: return redrawwin(w);
    case 33: return wredrawln(w, a1, a2);
    case 34: wsyncup(w); return OK;
    case 35: wsyncdown(w); return OK;
    case 36: wcursyncup(w); return OK;
    case 37: return is_wintouched(w) ? 1 : 0;
    case 38: return is_linetouched(w, a1) ? 1 : 0;
    case 39: return wenclose(w, a1, a2) ? 1 : 0;
    case 40: return wgetch(w);
    case 41: return mvwdelch(w, a1, a2);
    case 42: return mvwgetch(w, a1, a2);
    default: return ERR;
    }
}

int32_t bp_curses_win_getyx(uint64_t win, int32_t kind, int32_t *out2,
                            size_t out2_n) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || out2_n < 2) return ERR;
    int gy = 0, gx = 0;
    if (kind == 0) getyx(w, gy, gx);
    else if (kind == 1) getmaxyx(w, gy, gx);
    else if (kind == 2) getbegyx(w, gy, gx);
    else getparyx(w, gy, gx);
    out2[0] = gy;
    out2[1] = gx;
    return OK;
}

int32_t bp_curses_win_attr(uint64_t win, int32_t op, int64_t attr) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    switch (op) {
    case 0: return wattron(w, (int)attr);
    case 1: return wattroff(w, (int)attr);
    case 2: return wattrset(w, (int)attr);
    case 3: return wbkgd(w, (chtype)attr);
    case 4: wbkgdset(w, (chtype)attr); return OK;
    default: return ERR;
    }
}

int64_t bp_curses_win_getbkgd(uint64_t win) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    return w ? (int64_t)getbkgd(w) : 0;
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
    cchar_t cch;
    if (bp_make_cchar(1, (int64_t)cp, attr, &cch) == ERR) return ERR;
    if (op == 3) return wbkgrnd(w, &cch);
    if (op == 4) { wbkgrndset(w, &cch); return OK; }
    return ERR;
}

int32_t bp_curses_win_addch(uint64_t win, int32_t has_yx, int32_t y, int32_t x,
                            int64_t ch, int32_t op) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    if (op == 0) {
        return has_yx ? mvwaddch(w, y, x, (chtype)ch) : waddch(w, (chtype)ch);
    } else if (op == 1) {
        return has_yx ? mvwinsch(w, y, x, (chtype)ch) : winsch(w, (chtype)ch);
    } else {
        if (has_yx && wmove(w, y, x) == ERR) return ERR;
        return wechochar(w, (chtype)ch);
    }
}

int32_t bp_curses_win_addwch(uint64_t win, int32_t has_yx, int32_t y,
                             int32_t x, uint32_t cp, int64_t attr,
                             int32_t op) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    cchar_t cch;
    if (bp_make_cchar(1, (int64_t)cp, attr, &cch) == ERR) return ERR;
    if (op == 0) {
        return has_yx ? mvwadd_wch(w, y, x, &cch) : wadd_wch(w, &cch);
    } else if (op == 1) {
        return has_yx ? mvwins_wch(w, y, x, &cch) : wins_wch(w, &cch);
    } else {
        if (has_yx && wmove(w, y, x) == ERR) return ERR;
        return wecho_wchar(w, &cch);
    }
}

int32_t bp_curses_win_addstr(uint64_t win, int32_t has_yx, int32_t y, int32_t x,
                             const uint8_t *s, size_t s_len, int32_t n,
                             int32_t has_attr, int64_t attr, int32_t is_ins) {
    (void)s_len;
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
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
    return rc;
}

int32_t bp_curses_win_box(uint64_t win, int64_t verch, int64_t horch) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    return w ? box(w, (chtype)verch, (chtype)horch) : ERR;
}

int32_t bp_curses_win_box_w(uint64_t win, int32_t vw, int64_t v, int32_t hw,
                            int64_t h) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    cchar_t cv, ch;
    const cchar_t *vp = NULL;
    const cchar_t *hp = NULL;
    if (vw || v != 0) {
        if (bp_make_cchar(vw, v, 0, &cv) == ERR) return ERR;
        vp = &cv;
    }
    if (hw || h != 0) {
        if (bp_make_cchar(hw, h, 0, &ch) == ERR) return ERR;
        hp = &ch;
    }
    return box_set(w, vp, hp);
}

int32_t bp_curses_win_border(uint64_t win, int64_t ls, int64_t rs, int64_t ts,
                             int64_t bs, int64_t tl, int64_t tr, int64_t bl,
                             int64_t br) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    return w ? wborder(w, (chtype)ls, (chtype)rs, (chtype)ts, (chtype)bs,
                       (chtype)tl, (chtype)tr, (chtype)bl, (chtype)br)
             : ERR;
}

int32_t bp_curses_win_border_w(uint64_t win, const int32_t *wflags,
                               size_t wcap, const int64_t *vals, size_t vcap) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || wcap < 8 || vcap < 8) return ERR;
    cchar_t cs[8];
    const cchar_t *ps[8];
    for (int i = 0; i < 8; i++) {
        if (wflags[i] || vals[i] != 0) {
            if (bp_make_cchar(wflags[i], vals[i], 0, &cs[i]) == ERR) return ERR;
            ps[i] = &cs[i];
        } else {
            ps[i] = NULL;
        }
    }
    return wborder_set(w, ps[0], ps[1], ps[2], ps[3], ps[4], ps[5], ps[6],
                       ps[7]);
}

int32_t bp_curses_win_line(uint64_t win, int32_t is_v, int32_t has_yx,
                           int32_t y, int32_t x, int64_t ch, int32_t n) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    if (is_v) {
        return has_yx ? mvwvline(w, y, x, (chtype)ch, n)
                      : wvline(w, (chtype)ch, n);
    }
    return has_yx ? mvwhline(w, y, x, (chtype)ch, n)
                  : whline(w, (chtype)ch, n);
}

int32_t bp_curses_win_line_w(uint64_t win, int32_t is_v, int32_t has_yx,
                             int32_t y, int32_t x, uint32_t cp, int64_t attr,
                             int32_t n) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    cchar_t cch;
    if (bp_make_cchar(1, (int64_t)cp, attr, &cch) == ERR) return ERR;
    if (is_v) {
        return has_yx ? mvwvline_set(w, y, x, &cch, n)
                      : wvline_set(w, &cch, n);
    }
    return has_yx ? mvwhline_set(w, y, x, &cch, n)
                  : whline_set(w, &cch, n);
}

int32_t bp_curses_win_chgat(uint64_t win, int32_t has_yx, int32_t y, int32_t x,
                            int32_t num, int64_t attr) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    short pair = (short)PAIR_NUMBER((attr_t)attr);
    attr_t a = (attr_t)(attr & ~A_COLOR);
    return has_yx ? mvwchgat(w, y, x, num, a, pair, NULL)
                  : wchgat(w, num, a, pair, NULL);
}

int64_t bp_curses_win_inch(uint64_t win, int32_t has_yx, int32_t y, int32_t x) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return (int64_t)ERR;
    return (int64_t)(has_yx ? mvwinch(w, y, x) : winch(w));
}

int32_t bp_curses_win_instr(uint64_t win, int32_t has_yx, int32_t y, int32_t x,
                            int32_t n, uint8_t *buf, size_t cap) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || cap < 2) return ERR;
    int req = (n < 0 || (size_t)n >= cap) ? (int)(cap - 1) : n;
    int rc = has_yx ? mvwinnstr(w, y, x, (char *)buf, req)
                    : winnstr(w, (char *)buf, req);
    if (rc == ERR) return ERR;
    return rc;
}

int32_t bp_curses_win_getstr(uint64_t win, int32_t has_yx, int32_t y,
                             int32_t x, int32_t n, uint8_t *buf, size_t cap) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL || cap < 2) return ERR;
    int req = (n < 0 || (size_t)n >= cap) ? (int)(cap - 1) : n;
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
    if (has_rect) {
        return copywin(sw, dw, sminrow, smincol, dminrow, dmincol, dmaxrow,
                       dmaxcol, is_overwrite ? 0 : 1);
    }
    return is_overwrite ? overwrite(sw, dw) : overlay(sw, dw);
}

int32_t bp_curses_win_prefresh(uint64_t win, int32_t is_nout, int32_t pminrow,
                               int32_t pmincol, int32_t sminrow,
                               int32_t smincol, int32_t smaxrow,
                               int32_t smaxcol) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return ERR;
    return is_nout
               ? pnoutrefresh(w, pminrow, pmincol, sminrow, smincol, smaxrow,
                              smaxcol)
               : prefresh(w, pminrow, pmincol, sminrow, smincol, smaxrow,
                          smaxcol);
}

/* ---- Panel operations (`_curses_panel`) -------------------------------- */

uint64_t bp_panel_new(uint64_t win) {
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (w == NULL) return 0;
    return (uint64_t)(uintptr_t)new_panel(w);
}

int32_t bp_panel_del(uint64_t pan) {
    if (pan == 0) return OK;
    return del_panel((PANEL *)(uintptr_t)pan);
}

uint64_t bp_panel_op_ptr(uint64_t pan, int32_t op) {
    PANEL *p = (PANEL *)(uintptr_t)pan;
    PANEL *r = NULL;
    switch (op) {
    case 0: r = panel_above(p); break;
    case 1: r = panel_below(p); break;
    default: break;
    }
    return (uint64_t)(uintptr_t)r;
}

int32_t bp_panel_op(uint64_t pan, int32_t op, int32_t a1, int32_t a2) {
    PANEL *p = (PANEL *)(uintptr_t)pan;
    switch (op) {
    case 0: update_panels(); return OK;
    case 1: return p ? bottom_panel(p) : ERR;
    case 2: return p ? top_panel(p) : ERR;
    case 3: return p ? hide_panel(p) : ERR;
    case 4: return p ? show_panel(p) : ERR;
    case 5: return p ? (panel_hidden(p) ? 1 : 0) : ERR;
    case 6: return p ? move_panel(p, a1, a2) : ERR;
    default: return ERR;
    }
}

int32_t bp_panel_replace(uint64_t pan, uint64_t win) {
    PANEL *p = (PANEL *)(uintptr_t)pan;
    WINDOW *w = (WINDOW *)(uintptr_t)win;
    if (p == NULL || w == NULL) return ERR;
    return replace_panel(p, w);
}
