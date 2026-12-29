/* What the demos share: division and floats without a library, sines, the picture over the serial line */
#ifndef DEMO_COMMON_H
#define DEMO_COMMON_H
#ifdef HOST                             /* demo.py: the same code on the computer, its writes into an array */
#include <stdio.h>
#include <stdlib.h>
typedef unsigned u32;
static u32 mem[1 << 21];
static void burst(u32 at, const u32 *w) { for (int i = 0; i < 8; i++) mem[at + i] = w[i]; }
#else
#include "../gpu.h"
#define UN 180                          /* a serial bit is 6 + 3 * UN cycles: 115200 baud */
#define SDELAY 179
#include "../uart.h"
#include "../gpu.hpp"
/* (GCC calls it for copies of structures, which are whole words here; there is no C library). Words only */
#ifdef __cplusplus
extern "C"
#endif
void *memcpy(void *d, const void *s, unsigned n) { unsigned *a = (unsigned *)d; const unsigned *b = (const unsigned *)s; for (n >>= 2; n; n--) *a++ = *b++; return d; }
#endif
#ifdef HOST
#include "../gpu.hpp"
#endif
#include "../cubes/sin.h"

#define W 640
#define H 480
#ifndef FRAME1
#define FRAME1 0x1A0000u                /* SDRAM words: the two frames are at 0 and here */
#endif

static int clz(u32 v) { int n = 0; if (!(v >> 16)) { n = 16; v <<= 16; } if (!(v >> 24)) { n += 8; v <<= 8; } if (!(v >> 28)) { n += 4; v <<= 4; } if (!(v >> 30)) { n += 2; v <<= 2; } return n + !(v >> 31); }
static u32 udiv(u32 n, u32 d) {         /* the core has no division */
    u32 q = 0, r = 0;
    if (!n) return 0;
    for (int i = 31 - clz(n); i >= 0; i--) { r = r << 1 | (n >> i & 1); if (r >= d) { r -= d; q |= 1u << i; } }
    return q;
}
static __attribute__((unused)) int sdiv(int n, int d) { u32 q = udiv(n < 0 ? -n : n, d < 0 ? -d : d); return (n < 0) != (d < 0) ? -(int)q : (int)q; }
/* Floats as their bits, cut, not rounded. Many numbers over the same divisor: its reciprocal once (recip), then one multiplication each (over) */
typedef struct { u32 r, s; int e; } Recip;                  /* r: 2^62 over the divisor moved up to bit 31; s: its sign */
static Recip recip(int d) {
    u32 a = d < 0 ? -d : d; int sh = clz(a); a <<= sh;
    u32 q = 0, rem = 0x40000000u;                           /* 2^62 = rem * 2^32 */
    if (a == 0x80000000u) q = 0x80000000u;
    else for (int i = 0; i < 32; i++) { u32 top = rem >> 31; rem <<= 1; q <<= 1; if (top || rem >= a) { rem -= a; q |= 1; } }
    Recip x = {q, d < 0 ? 0x80000000u : 0, sh};
    return x;
}
static u32 over(int n, const Recip *d) {
    if (!n) return 0;
    u32 a = n < 0 ? -n : n; int sh = clz(a);
    u32 q = (u32)((unsigned long long)(a << sh) * d->r >> 32); int k = clz(q);
    return ((n < 0 ? 0x80000000u : 0) ^ d->s) | (u32)(128 - k + d->e - sh) << 23 | (q << k >> 8 & 0x7FFFFF);
}
static u32 itof(int n) {
    if (!n) return 0;
    u32 a = n < 0 ? -n : n; int sh = clz(a);
    return (n < 0 ? 0x80000000u : 0) | (u32)(158 - sh) << 23 | (a << sh >> 8 & 0x7FFFFF);
}
static __attribute__((unused)) u32 fdiv(int n, int d) { Recip r = recip(d); return over(n, &r); }
static int isin(int a) { a &= 255; int i = a & 63, v = a & 64 ? SIN[64 - i] : SIN[i]; return a & 128 ? -v : v; }      /* a: 256 a turn; -> 1/16384 */

#ifndef HOST
/* the picture at SDRAM word `at`: "PIC", two numbers, 640 x 480 x 2 bytes */
static void send(u32 at, u32 a, u32 b) {
    P4("PIC "); hex(a); hex(b); nl();
    for (u32 y = at; y < at + H * 512; y += 512) for (u32 x = y; x < y + W / 2; x += 8) {
        IO[131] = x; for (int i = 0; i < 8; i++) { u32 w = IO[136 + i]; for (int k = 0; k < 4; k++, w >>= 8) put(w); }
    }
}
/* REEL (reel.py): the demos one after the other without a pause. REEL is the frame after which this one ends. It ends with the frame at 0 on the screen, which stays
   there while reel.cpp brings what the next one needs: every demo draws its first frame at FRAME1. What a demo works out once, before its first frame, is in the memory already */
#ifdef REEL
static void reel_end(u32 fb, u32 frame) {
    if (!frame) { put4('b'); nl(); }                                       /* (the first frame is there: reel.py's clock) */
    if (fb || frame < REEL) return;
    gpu::free_to_draw(true); wait_idle(); put4('x'); nl();
    __asm__ volatile("jr %0" : : "r"(0x7F8000)); __builtin_unreachable();
}
#endif
/* after a frame: show it at 30 frames/s at the most; a byte on the serial line: send it */
static void show(u32 fb, u32 f0, u32 a, u32 b) {
    while ((int)(status() ^ f0) >= 0);                                     /* (bit 31: the screen's fields) */
    gpu::show_frame(fb);
#ifdef SUM                              /* a check sum of every frame instead, to compare circuits (the picture itself takes a minute) */
    u32 s[4] = {0, 0, 0, 0}, r[4] = {0, 0, 0, 0};     /* a lane's own (x % 4): the sum, and the sum of the sums: one wrong pixel can be found from them */
    for (u32 y = fb; y < fb + H * 512; y += 512) for (u32 x = y; x < y + W / 2; x += 8) {
        IO[131] = x;
        for (int i = 0; i < 8; i++) { u32 v = IO[136 + i], l = (i & 1) * 2; s[l] += v & 0xffff; r[l] += s[l]; s[l + 1] += v >> 16; r[l + 1] += s[l + 1]; }
    }
    put4('s'); hex(a); for (int l = 0; l < 4; l++) { hex(s[l]); hex(r[l]); } nl(); return;
#endif
    if (!(status() & 128)) {
        for (u32 q = 0; q < 1000000; q++) if (!(status() & 128)) q = 0;    /* 0.1 s of silence first: the board's USB bridge loses bytes when both ways are busy */
        send(fb, a, b);
    }
#ifdef REEL
    reel_end(fb, a);
#endif
}
#endif
#endif
