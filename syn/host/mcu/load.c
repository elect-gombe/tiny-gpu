/* Everything into the SDRAM, once, each burst looked at again; then the program that lies there (anim.c, at PLAYER) comes into this memory and runs.
   From the flash (behind boot.S), or -DSERIAL: over the serial line (behind bootser.S). The data are anim.py's: pieces of {bursts of 8 words (bit 31: zeros), address, words}, 0, the sum of the words that came (2 words)
     lod  words that the SDRAM did not give back, errors of the sum: both 0, or it stops here
   Lamp 1: the data is right */
#include "gpu.h"
#include "uart.h"
#ifdef SERIAL           /* the data over the serial line: a pause (FF, 00) behind each burst */
#include "serin.h"
static __attribute__((noinline)) u32 next(void) { u32 v = 0; for (int k = 4; k; k--) v = v << 8 | byte(); return v; }
#define PAUSE() sync()
#else
#ifndef DATA
#ifdef RVP
#define DATA 0x102000
#else
#define DATA 0x100800
#endif
#endif
#define next flash_next
#define PAUSE()
#endif
#ifdef RVP              /* (rv_pipe.sv: anim.c is part of this program) */
int player(void);
#define play player
#else
#define PLAYER 0x69800
#define WORDS 384       /* up to byte 1664, where this lies (rom.ld) */
static __attribute__((noinline, noreturn, section(".tail"))) void play(void) {
    volatile u32 *p = (volatile u32 *)128;
    for (u32 at = PLAYER; at < PLAYER + WORDS; at += 8) { IO[131] = at; for (int i = 0; i < 8; i++) *p++ = IO[136 + i]; }
    __asm__ volatile("jr %0" : : "r"(128)); __builtin_unreachable();
}
#endif
int main(void) {
    u32 n, a = 0, b = 0, bad = 0, w[8];
#ifdef SERIAL
    sync();
#else
    flash_open(DATA);
#endif
    while ((n = next()) != 0) {
        u32 at = next(), z = n >> 31;
        for (n &= 0x7FFFFFFF; n; n--, at += 8) {
            IO[128] = at;                                            /* (the eighth word starts the burst) */
            for (int i = 0; i < 8; i++) { u32 v = z ? 0 : next(); IO[64 + i] = w[i] = v; if (!z) { a += v; b += a; } }
            for (int i = 0; i < 7; i++) IO[64 + i] = at;             /* (the buffer: something else, so that the look at the SDRAM says something) */
            IO[131] = at; for (int i = 0; i < 8; i++) bad += IO[136 + i] != w[i];
            if (!z) PAUSE();
        }
        PAUSE();
    }
    n = (next() ^ a) | (next() ^ b);
#ifndef SERIAL
    flash_cs(1);
#endif
    P4("lod "); hex(bad); hex(n); nl(); IO[133] = n = !(n | bad);
    if (n) play();
    return 0;
}
