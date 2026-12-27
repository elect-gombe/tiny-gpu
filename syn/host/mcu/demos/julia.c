/* A Julia set that changes shape, computed for every pixel of every frame by the GPU (julia.s): a loop in floating point that ends at another turn in each
   thread. The CPU only writes a launch a row. 320 x 240, shown at 640 x 480. No host, no data. docs/demos.md */
#include "common.h"
#ifdef MANDEL                           /* mandel.c: the Mandelbrot set, falling into one of its valleys and out again */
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
#define LIST 0x101000u                  /* 240 launch descriptors of 24 words */
#define PAL 0x102800u                   /* NPAL colours, each twice in a word */
#define ROWS 240
#define COLS 320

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
#ifdef MANDEL
#define DIVE 280                        /* frames down: the step halves every 32 */
static void constants(u32 frame, u32 row, u32 fb_halves, u32 pal_halves, u32 *c) {
    u32 t = frame; while (t >= 2 * DIVE) t -= 2 * DIVE; if (t > DIVE) t = 2 * DIVE - t;
    for (int i = 0; i < 16; i++) c[i] = 0;
    c[0] = itof(-160); c[1] = fdiv(1, 80) - t * (1 << 18);                  /* a float's bits, taken down evenly: about 2^(-t / 32) / 80 */
    c[2] = itof((int)row - ROWS / 2); c[3] = fdiv(-743643, 1000000); c[4] = fdiv(131825, 1000000);
    c[5] = fb_halves + row * 2048; c[6] = fdiv(4, 1); c[7] = pal_halves;
}
#else
static void constants(u32 frame, u32 row, u32 fb_halves, u32 pal_halves, u32 *c) {
    for (int i = 0; i < 16; i++) c[i] = 0;
    c[0] = fdiv(-160, 100); c[1] = fdiv(1, 100); c[2] = fdiv((int)row - ROWS / 2, 100);
    c[3] = fdiv(isin(frame + 64) * 101, 16384 * 128); c[4] = fdiv(isin(frame) * 101, 16384 * 128);      /* c = 0.789 e^(it) */
    c[5] = fb_halves + row * 2048; c[6] = fdiv(4, 1); c[7] = pal_halves;
}
#endif
#define HALVES(word) (0x400000u | (word) * 2)    /* the GPU's address of an SDRAM word: in 16-bit halves, bit 22: anywhere */

#ifdef HOST
/* julia_host FRAME ROW FB_HALVES PAL_HALVES: the 16 constants of that row's launch; then the 72 colours' words */
int main(int argc, char **argv) {
    u32 c[16]; palette(); constants(strtoul(argv[1], 0, 0), strtoul(argv[2], 0, 0), strtoul(argv[3], 0, 0), strtoul(argv[4], 0, 0), c);
    for (int i = 0; i < 16; i++) printf("%x\n", c[i]);
    for (int i = 0; i < NPAL; i++) printf("%x\n", mem[PAL + i]);
    return 0;
}
#else
int main(void) {
    u32 back = FRAME1, frame = 0;
    for (u32 k = 0; k < sizeof SHADER / 4; k += 8) { u32 w[8]; for (u32 i = 0; i < 8; i++) w[i] = k + i < sizeof SHADER / 4 ? SHADER[k + i] : 0; burst(PROG_AT + k, w); }
    palette();
    P4(NAME4); nl();
    for (;;) {
        u32 f0;
        while (!(status() & 64) == !back);
        f0 = status(); wait_idle();
        for (u32 row = 0; row < ROWS; row++) {                              /* the list: 3: the last one, and 16 constants follow; 2: they follow */
            u32 d[8] = {row == ROWS - 1 ? 3 : 2, COLS, PAL, PAL, PAL, PAL, PROG_AT, 0}, c[16], at = LIST + row * 24;
            constants(frame, row, HALVES(back), HALVES(PAL), c);
            burst(at, d); burst(at + 8, c); burst(at + 16, c + 8);
        }
        run_list(LIST);
        show(back, f0, frame, ROWS);
        if (!(frame & 31)) { put4('f'); hex(frame); nl(); }
        back ^= FRAME1; frame++;
    }
}
#endif
