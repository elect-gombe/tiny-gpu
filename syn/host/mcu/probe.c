/* After standalone.c with -DSERIAL -DMON has filled the SDRAM (probe.py): what the GPU writes is set to 0 (ZERO = {address, words}, ..), FRAMES frames are drawn, then for every 64 words of
   REGIONS their sum goes out (or, DUMP, the words themselves), at last "end"; back to the loader, the SDRAM stays */
#include "gpu.h"
#include "uart.h"
#include "frame.h"
static const u32 zero[] = { ZERO }, regions[] = { REGIONS };
static __attribute__((noinline)) void word(u32 w) { for (int k = 4; k; k--, w >>= 8) put(w); }
#define IDLE() while (status() & (BUSY | 16))
int main(void) {
    if (FRAMES) for (const u32 *r = zero; r < zero + sizeof zero / 4; r += 2) for (u32 a = r[0]; a < r[0] + r[1]; a += 8) { IO[128] = a; for (int i = 0; i < 8; i++) IO[64 + i] = 0; }
    for (int f = 0; f < FRAMES; f++) {
        run_list(LIST); program(PROG);
#ifndef NODRAW
        for (const u32 *p = regs; p < regs + sizeof regs / 4; p++) reg(*p >> 24, *p & 0xFFFFFF);
        IDLE(); reg(1, 4); IDLE(); reg(1, COUNT); reg(1, 8); IDLE();
#endif
    }
    put4('d' | 'a' << 8 | 't' << 16 | ':' << 24);
    for (const u32 *r = regions; r < regions + sizeof regions / 4; r += 2)
        for (u32 a = r[0]; a < r[0] + r[1]; a += 64) {
            u32 s = 0, t = 0;
            for (u32 b = a; b < a + 64; b += 8) { IO[131] = b; for (int i = 0; i < 8; i++) { u32 w = IO[136 + i]; s += w; t += s;
#ifdef DUMP
                word(w);
#endif
            } }
            word(s ^ (t << 7 | t >> 25));
        }
    put4('e' | 'n' << 8 | 'd' << 16);
    ((void (*)(void))1920)(); __builtin_unreachable();
}
