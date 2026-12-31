/* Checks the stack switch of ctypes_shim.c, which no Python code can see:
 * a new stack must start as the ABI of the architecture demands, and a
 * switch must keep the registers that a function call preserves.
 *
 * Build: cc -std=gnu11 -O1 tests/ffi/stack_switch_test.c -lffi -lpthread
 */
#include <stdio.h>

#include "../../src/ffi/ctypes_shim.c"

#define SMALL_STACK ((size_t)64 << 10)
#define ROUNDS 3

static void *g_main_side, *g_other_side;
static int g_misaligned = -1;
static int g_rounds;

/* A local that needs 16 bytes is only aligned if the stack was, because the
 * compiler relies on the ABI instead of aligning it again. */
__attribute__((noinline)) static int stack_misalignment(void) {
    _Alignas(16) volatile char probe[16];
    probe[0] = 0;
    uintptr_t address = (uintptr_t)probe;
    __asm__ volatile("" : "+r"(address));
    return (int)(address & 15);
}

static void other_side(void *arg) {
    g_misaligned = arg == &g_rounds ? stack_misalignment() : -1;
    for (;;) {
        g_rounds++;
        bp_ct_switch(&g_other_side, g_main_side);
    }
}

/* Enough live values to fill the callee-saved registers. */
__attribute__((noinline)) static int registers_survive(double x, long n) {
    long a = n + 1, b = n * 3, c = n ^ 5, d = n - 7, e = n * n;
    double f = x * 2, g = x + 3, h = x / 4;
    for (int i = 1; i < ROUNDS; i++) {
        bp_ct_switch(&g_main_side, g_other_side);
    }
    return a == n + 1 && b == n * 3 && c == (n ^ 5) && d == n - 7
        && e == n * n && f == x * 2 && g == x + 3 && h == x / 4;
}

int main(void) {
    char *stack = aligned_alloc(16, SMALL_STACK);
    if (stack == NULL) { return 2; }
    void *start = first_frame(stack + SMALL_STACK, other_side, &g_rounds);
    bp_ct_switch(&g_main_side, start);

    int kept = registers_survive(1.5, 1234);
    printf("misaligned by %d, registers kept: %d, rounds: %d\n",
        g_misaligned, kept, g_rounds);
    free(stack);
    return g_misaligned == 0 && kept && g_rounds == ROUNDS ? 0 : 1;
}
