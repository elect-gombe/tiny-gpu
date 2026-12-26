/* Started by the loader (boot.S), without a host: the flash's data into the SDRAM (image.py), a frame again and again, and tests of all of it, told on the serial line:
     fls  the flash's words: errors of their sum (0: right), the sum
     ram  the SDRAM against the flash: words that differ (in all)
     frm  frames drawn, of them wrong (the sum of the picture against image.py's), the last sum, time up to the triangles, time of the pixels (units of 23 cycles)
   Lamps: 1 the data is right, 2 the last picture is. A byte sent to the board (hold the line low): the picture, 240 lines of 160 words, the first byte the lowest, behind the word "PIC\n" */
#include "gpu.h"
#include "uart.h"
#include "frame.h"
#define DATA 0x100800
#ifndef FRAMES
#define FRAMES 0        /* the simulation: end after so many */
#define EVERY 16        /* tell after so many */
#else
#define EVERY 1
#endif
struct sum { u32 a, b; };
#define ADD(s, w) (s.a += (w), s.b += s.a)
/* until status & mask == want; 23 cycles a turn, counted */
static __attribute__((noinline)) u32 until(u32 mask, u32 want) {
    u32 n = 0, t;
    __asm__ volatile("1: lw %1, 0(%2)\n addi %0, %0, 1\n and %1, %1, %3\n bne %1, %4, 1b" : "+r"(n), "=&r"(t) : "r"(IO), "r"(mask), "r"(want));
    return n;
}
#define IDLE() until(BUSY | 16, 0)
static __attribute__((noinline)) struct sum picture(int out) {
    struct sum s = {0, 0};
    for (u32 y = 0; y < 240 * 256; y += 256) for (u32 x = y; x < y + 160; x += 8) {
        IO[131] = x;
        for (int i = 0; i < 8; i++) { u32 w = IO[136 + i]; ADD(s, w); if (out) for (int k = 4; k; k--, w >>= 8) put(w); }
    }
    return s;
}
int main(void) {
    struct sum s = {0, 0}; u32 n, bad = 0, good, frames = 0, wrong = 0, t0, t1;
    nl(); P4("tiny"); P4(" GPU"); nl();
    for (int pass = 0; pass < 2; pass++) {
        flash_open(DATA);
        while ((n = flash_next()) != 0) {                           /* bursts of 8 words (bit 31: zeros), address */
            u32 at = flash_next(), z = n >> 31; if (!pass) { ADD(s, n); ADD(s, at); }
            for (n &= 0x7FFFFFFF; n; n--, at += 8) {
                IO[pass ? 131 : 128] = at;
                for (int i = 0; i < 8; i++) { u32 w = z ? 0 : flash_next(); if (pass) bad += IO[136 + i] != w; else { IO[64 + i] = w; if (!z) ADD(s, w); } }
            }
        }
        if (!pass) { u32 e = (flash_next() ^ s.a) | (flash_next() ^ s.b); P4("fls "); hex(e); hex(s.b); nl(); good = !e; }
    }
    flash_next(); flash_next(); struct sum e; e.a = flash_next(); e.b = flash_next(); flash_cs(1);
    P4("ram "); hex(bad); nl(); good &= !bad; IO[133] = good;
    for (;;) {
        ctrl(7, LIST); t0 = until(DONE, DONE); program(PROG);
        for (const u32 *p = regs; p < regs + sizeof regs / 4; p += 2) reg(p[0], p[1]);
        IDLE(); reg(1, 4); IDLE(); reg(1, COUNT); reg(1, 8); t1 = IDLE();
        s = picture(0); n = s.a != e.a || s.b != e.b; frames++; wrong += n; IO[133] = good | (!n) << 1;
        if (frames == 1 || n || !(frames & (EVERY - 1))) { P4("frm "); hex(frames); hex(wrong); hex(s.b); hex(t0); hex(t1); nl(); }
        if (frames == FRAMES) { put(4); return 0; }
        if (!(status() & 128)) { P4("PIC\n"); picture(1); nl(); }
    }
}
