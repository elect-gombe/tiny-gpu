/* A Julia set that changes shape, 640 x 480, computed anew for every frame by the GPU (shaders/demos/fractal.cpp): a loop in floating point that ends at another turn in each
   thread. The CPU only writes the launches' constants. No host, no data. docs/demos.md */
#include "common.h"
#ifdef MANDEL                           /* mandel.cpp: the Mandelbrot set, falling into one of its valleys and out again */
#include "mandel_h.h"
#define SHADER mandel_s
#define NAME4 "mand"
#define TURNS 128
#else
#include "julia_h.h"
#define SHADER julia_s
#define NAME4 "juli"
#define TURNS 64
#endif
#define NPAL (TURNS + 8)

#define PROG_AT 0x100000u
#define LIST 0x104000u                  /* NLIST launch descriptors of 24 words */
#define PAL 0x102800u                   /* NPAL colours, each twice in a word */
#define NLIST (H / 2 * 4)
#define ONE 29                          /* places in fixed point: 1.0 is 1 << ONE */

static u32 mix(const unsigned char *a, const unsigned char *b, int t) {       /* t: 0 .. 15 */
    int r = a[0] + ((b[0] - a[0]) * t >> 4), g = a[1] + ((b[1] - a[1]) * t >> 4), c = a[2] + ((b[2] - a[2]) * t >> 4);
    u32 p = (r >> 3) << 11 | (g >> 2) << 5 | c >> 3; return p | p << 16;
}
static void palette(void) {             /* 4 steps from colour to colour: dark blue, blue, white, orange, red, and again; inside the set (TURNS): black */
    static const unsigned char key[6][4] = {{4, 4, 30}, {20, 60, 160}, {90, 200, 240}, {255, 250, 220}, {255, 140, 20}, {120, 20, 10}};
    u32 w[8];
    for (int n = 0; n < NPAL; n++) {
        int k = n >> 2, t = (n & 3) * 4; while (k >= 6) k -= 6;
        w[n & 7] = n >= TURNS ? 0 : mix(key[k], key[k < 5 ? k + 1 : 0], t);
        if ((n & 7) == 7) burst(PAL + n - 7, w);
    }
}
static u32 real(int x) { return x ? itof(x) - (ONE << 23) : 0; }
struct View { int step, x, y; u32 cx, cy, own; };                           /* from pixel to pixel, the middle; the set's c, and is it (as a float) the pixel's own? */
#ifdef MANDEL
#define DIVE 280                        /* frames down: the step halves every 32 */
static View view(u32 frame) {
#ifdef REEL
    frame *= 8;
#endif
    u32 t = frame; while (t >= 2 * DIVE) t -= 2 * DIVE; if (t > DIVE) t = 2 * DIVE - t;
    u32 s = fdiv(1, 160) - t * (1 << 18);                                   /* a float's bits, taken down evenly: about 2^(-t / 32) / 160 */
    return {(int)(((s & 0x7FFFFF) | 0x800000) >> (150 - ONE - (s >> 23))), -399240234, 70773008, 0, 0, 0x3F800000};       /* -0.743643, 0.131825 */
}
#else
static View view(u32 frame) {
#ifdef REEL
    frame *= 2;
#endif
    return {(1 << ONE) / 200, 0, 0, fdiv(isin(frame + 64) * 101, 16384 * 128), fdiv(isin(frame) * 101, 16384 * 128), 0};      /* c = 0.789 e^(it) */
}
#endif
template <class F> static void launches(F f) { u32 l = 0; for (u32 p = 0; p < H / 2; p++) f(l++, p, 3); for (u32 p = 0; p < H / 2; p++) for (u32 k = 0; k < 3; k++) f(l++, p, k); }
/* the launches: the even rows' even pixels first, then for each pair of rows: the upper one's odd pixels, the lower one's even ones, its odd ones */
static void constants(const View &v, u32 pair, u32 k, u32 fb_halves, u32 pal_halves, u32 (&a)[8], u32 (&b)[8]) {        /* k: 0 .. 2, 3: the first pixels */
    const bool first = k == 3;
    u32 row = 2 * pair + (k == 1 || k == 2), odd = k == 0 || k == 2; int y = v.y + ((int)row - H / 2) * v.step;
    a[0] = real(v.x + ((int)odd - W / 2) * v.step); a[1] = real(2 * v.step); a[2] = v.own ? real(y) : v.cy; a[3] = 0x40000000; a[4] = 0x40800000; a[5] = v.cx; a[6] = v.own; a[7] = real(y);
    b[0] = fb_halves + row * 1024; b[1] = first ? 0 : fb_halves + pair * 2048; b[2] = odd ? 2 : 0; b[3] = k && pair < H / 2 - 1 ? 2048 : 0;
    b[4] = first ? 0 : odd ? 0xFFFF : 0xFFFF0000; b[5] = pal_halves; b[6] = first ? 1024 : 0; b[7] = 0;
}
#ifdef HOST
/* julia_host FRAME FB_HALVES PAL_HALVES: the launches (their number, 16 constants each), then the colours' words */
int main(int argc, char **argv) {
    palette();
    if (argc > 4) { gpu::upload(PROG_AT, SHADER); FILE *f = fopen(argv[4], "wb"); fwrite(mem, 4, 1 << 21, f); fclose(f); return 0; }   /* reel.py: the SDRAM before the first frame */
    const View v = view(strtoul(argv[1], 0, 0)); printf("%x\n", NLIST);
    launches([&](u32, u32 p, u32 k) {
        u32 a[8], b[8]; constants(v, p, k, strtoul(argv[2], 0, 0), strtoul(argv[3], 0, 0), a, b);
        for (u32 x : a) printf("%x\n", x);
        for (u32 x : b) printf("%x\n", x);
    });
    for (int i = 0; i < NPAL; i++) printf("%x\n", mem[PAL + i]);
    return 0;
}
#else
int main(void) {
    u32 back = FRAME1, frame = 0;
    const gpu::List list{LIST};
#ifndef REEL
    gpu::upload(PROG_AT, SHADER);
    palette();
#endif
    for (u32 l = 0; l < NLIST; l++) list.put(l, {W / 2, 0, {PAL, PAL, PAL, PAL}, PROG_AT}, l == NLIST - 1);
    P4(NAME4); nl();
    for (;;) {
        u32 f0;
        gpu::free_to_draw(back != 0);
        f0 = status(); wait_idle();
#ifdef STILL                            /* the same picture again and again, to measure (with NOWAIT) */
        const View v = view(STILL);
#else
        const View v = view(frame);
#endif
        launches([&](u32 l, u32 p, u32 k) { u32 a[8], b[8]; constants(v, p, k, gpu::far(back), gpu::far(PAL), a, b); list.constants(l, 0, a); list.constants(l, 1, b); });
        gpu::run(LIST);
        show(back, f0, frame, NLIST);
        if (!(frame & 7)) { put4('f'); hex(frame); nl(); }
        back ^= FRAME1; frame++;
    }
}
#endif
