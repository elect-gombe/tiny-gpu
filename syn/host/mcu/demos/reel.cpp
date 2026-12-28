/* Between two demos (reel.py): brings what the next one needs to where it wants it, then its program, and jumps there. It stays at byte 0x7F8000; the demos (common.h: reel_end) jump
   to its start. The last picture of the demo before, at word 0, is not touched. The moves were worked out on the computer (reel_table.h) */
#include "../gpu.h"
#include "reel_table.h"                 /* MOVES: from | to << 16, in cells of 64 words, and CELLS, how many; STEPS[][4]: first move, how many, where the program lies, its bursts; NSTEP, AGAIN: the step after the last */
#define PROGRAM 0x7F0000u
static u32 step = 0;                    /* (crt.S leaves it alone) */
static inline void look(u32 at, u32 *w) { IO[131] = at; for (int i = 0; i < 8; i++) w[i] = IO[136 + i]; }
int main(void) {
    const u32 *s = STEPS[step]; u32 w[8];
    step = step + 1 == NSTEP ? AGAIN : step + 1;
    for (u32 m = s[0]; m < s[0] + s[1]; m++) {
        u32 a = (MOVES[m] & 0xFFFF) << 6, b = MOVES[m] >> 16 << 6;
        for (u32 n = (u32)CELLS[m] << 3; n; n--, a += 8, b += 8) { look(a, w); burst(b, w); }
    }
    volatile u32 *p = (volatile u32 *)PROGRAM;                                      /* through the cache, which holds the last program's words */
    for (u32 a = s[2], n = s[3]; n; n--, a += 8) { look(a, w); for (int i = 0; i < 8; i++) *p++ = w[i]; }
    for (u32 i = 0; i < 2048; i += 32) (void)*(volatile u32 *)(0x7F8000 + i);       /* nothing of the last demo's stays in the cache */
    __asm__ volatile("jr %0" : : "r"(PROGRAM)); __builtin_unreachable();
}
