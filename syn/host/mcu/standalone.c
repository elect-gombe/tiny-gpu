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
#ifdef SERIAL           /* the data over the serial line (bootser.S), sent twice (serial.py), nothing from the flash: SERIAL = D of bootser.S */
static __attribute__((noinline)) u32 byte(void) {
        u32 b, n = 10, t; while ((b = status() & 128) != 0);
        __asm__ volatile(" li %2, %4\n j 2f\n1: lw %2, 0(%3)\n andi %2, %2, 128\n srli %0, %0, 1\n or %0, %0, %2\n li %2, %5\n2: addi %2, %2, -1\n bnez %2, 2b\n addi %1, %1, -1\n bnez %1, 1b"
            : "+r"(b), "+r"(n), "=&r"(t) : "r"(IO), "i"((SERIAL - 1) / 2), "i"(SERIAL));
        return b;
}
static __attribute__((noinline)) u32 next(void) { u32 v = 0; for (int k = 4; k; k--) v = v << 8 | byte(); return v; }
/* nobody listens while something is printed or filled with zeros: there the line has bytes FF (after them any low bit is a start bit) and then one 00 */
static inline void sync(void) { while (byte()); }
#define OPEN() sync()
#define CLOSE() 0
#else
#define next flash_next
#define sync()
#define OPEN() flash_open(DATA)
#define CLOSE() flash_cs(1)
#endif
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
#ifndef SERIAL
    nl(); P4("tiny"); P4(" GPU"); nl();
#endif
    for (int pass = 0; pass < 2; pass++) {
        OPEN();
        while ((n = next()) != 0) {                           /* bursts of 8 words (bit 31: zeros), address */
            u32 at = next(), z = n >> 31; if (!pass) { ADD(s, n); ADD(s, at); }
            for (n &= 0x7FFFFFFF; n; n--, at += 8) {
                IO[pass ? 131 : 128] = at;
                for (int i = 0; i < 8; i++) { u32 w = z ? 0 : next(); if (pass) bad += IO[136 + i] != w; else { IO[64 + i] = w; if (!z) ADD(s, w); } }
            }
            if (z) sync();
        }
        if (!pass) { u32 e = (next() ^ s.a) | (next() ^ s.b); P4("fls "); hex(e); hex(s.b); nl(); good = !e; }
    }
    next(); next(); struct sum e; e.a = next(); e.b = next(); CLOSE();
    P4("ram "); hex(bad); nl(); good &= !bad; IO[133] = good;
#ifdef MON              /* back to the loader, the data stays: the next program is probe.c */
    ((void (*)(void))1920)(); __builtin_unreachable();
#endif
    for (;;) {
        ctrl(7, LIST); t0 = until(DONE, DONE); program(PROG);
        for (const u32 *p = regs; p < regs + sizeof regs / 4; p++) reg(*p >> 24, *p & 0xFFFFFF);
        IDLE(); reg(1, 4); IDLE(); reg(1, COUNT); reg(1, 8); t1 = IDLE();
        s = picture(0); n = s.a != e.a || s.b != e.b; frames++; wrong += n; IO[133] = good | (!n) << 1;
        if (frames == 1 || n || !(frames & (EVERY - 1))) { P4("frm "); hex(frames); hex(wrong); hex(s.b); hex(t0); hex(t1); nl(); }
        if (frames == FRAMES) { put(4); return 0; }
        if (!(status() & 128)) { P4("PIC\n"); picture(1); nl(); }
    }
}
