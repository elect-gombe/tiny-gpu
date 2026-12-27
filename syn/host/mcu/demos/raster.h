/* The drawing that knot.c, terrain.c and waves.c share: records for knot_ps.s (depth, and a place in the texture, each a plane over the screen), the texture,
   the loop of frames. A demo gives: NAME4 (4 letters, told on the serial line), CLEAR, texel(x, y) of its 128 x 64 texture, setup() and scene(frame) */
#include "common.h"
#include "knot_ps.h"

#define PROG_AT 0x100000u
#define RBASE0 0x40000u                 /* records, 32 words a pair; two sets */
#define RBASE1 0x50000u
#define ABASE0 0xE0000u                 /* y table, a word a pair */
#define ABASE1 0xE8000u
#define TEX_AT 0x90000u
#define ONE 256
#define MAXPAIRS 1800

typedef struct { int x, y, d, u, v, nz; } Scr;                  /* 1/16 pixel; depth 0 (near) .. 65535; texture in 1/256 texel; nz: the demo's own */
static u32 texel(int x, int y);
static void setup(void);
static void scene(u32 frame);

static u32 rgb(int r, int g, int b) { r = r > 255 ? 255 : r < 0 ? 0 : r; g = g > 255 ? 255 : g < 0 ? 0 : g; b = b > 255 ? 255 : b < 0 ? 0 : b; return (r >> 3) << 11 | (g >> 2) << 5 | b >> 3; }
static __attribute__((unused)) int root(u32 v) { u32 r = 0; for (u32 b = 1u << 15; b; b >>= 1) if ((r | b) * (r | b) <= v) r |= b; return r; }
static void make_texture(void) {        /* 8 x 8 tiles of 32 words, as the texture cache reads them; a word: two texels */
    u32 w[8];
    for (int tv = 0; tv < 8; tv++) for (int tu = 0; tu < 16; tu++) for (int k = 0; k < 32; k += 8) {
        for (int i = 0; i < 8; i++) { int x = tu * 8 + ((k + i) & 3) * 2, y = tv * 8 + ((k + i) >> 2); w[i] = texel(x, y) | texel(x + 1, y) << 16; }
        burst(TEX_AT + (tv * 16 + tu) * 32 + k, w);
    }
}

/* ---- records */
static u32 rbase, abase, npair, ytab[8];
/* a record and its word of the y table: r[0 .. 11], r[17 ..] are filled; p: its four corners */
static void put_pair(u32 *r, const Scr *p[4], int mind, int neg0, int neg1) {
    int minx = p[0]->x, maxx = minx, miny = p[0]->y, maxy = miny;
    for (int i = 1; i < 4; i++) { if (p[i]->x < minx) minx = p[i]->x; if (p[i]->x > maxx) maxx = p[i]->x; if (p[i]->y < miny) miny = p[i]->y; if (p[i]->y > maxy) maxy = p[i]->y; }
    if (maxx <= 8 || maxy <= 8 || minx >= W * 16 || miny >= H * 16 || npair >= MAXPAIRS) return;
    r[12] = ((u32)(mind - 2 - 32768) & 0xFFFF) | (u32)neg0 << 31 | (u32)neg1 << 30;
    for (int i = 0; i < 4; i++) r[13 + i] = (p[i]->x & 0xFFFF) | (u32)p[i]->y << 16;
    for (int i = 0; i < 4; i++) burst(rbase + npair * 32 + i * 8, r + i * 8);
    if (minx < 0) minx = 0; if (miny < 0) miny = 0; if (maxx > 1023 * 16) maxx = 1023 * 16; if (maxy > 1023 * 16) maxy = 1023 * 16;
    ytab[npair & 7] = (u32)((maxy - 8) & 0xFC00) << 16 | (u32)((maxx - 8) & 0xFC00) << 10 | (miny & 0xFC00) | (minx & 0xFC00) >> 6;
    npair++; if (!(npair & 7)) burst(abase + npair - 8, ytab);
}
static int area_of(const Scr *a, const Scr *b, const Scr *c) { return (b->x - a->x) * (c->y - a->y) - (b->y - a->y) * (c->x - a->x); }
/* a triangle's numbers: 3 planes, as a value at the first corner and its steps in x and y */
static void planes(const Scr *a, const Scr *b, const Scr *c, int area, u32 *t) {
    int x1 = b->x - a->x, y1 = b->y - a->y, x2 = c->x - a->x, y2 = c->y - a->y;
    int v0[3] = {a->d - 32768, a->u, a->v}, z1[3] = {b->d - a->d, b->u - a->u, b->v - a->v}, z2[3] = {c->d - a->d, c->u - a->u, c->v - a->v};
    Recip r = recip(area);
    for (int k = 0; k < 3; k++) { t[3 * k] = itof(v0[k]); t[3 * k + 1] = over(z1[k] * y2 - z2[k] * y1, &r); t[3 * k + 2] = over(z2[k] * x1 - z1[k] * x2, &r); }
}
static __attribute__((unused)) void quad(const Scr *v0, const Scr *v1, const Scr *v2, const Scr *v3) {
    int minx = v0->x, maxx = v0->x, miny = v0->y, maxy = v0->y, mind = v0->d;
    { const Scr *v[3] = {v1, v2, v3}; for (int i = 0; i < 3; i++) { if (v[i]->x < minx) minx = v[i]->x; if (v[i]->x > maxx) maxx = v[i]->x; if (v[i]->y < miny) miny = v[i]->y; if (v[i]->y > maxy) maxy = v[i]->y; if (v[i]->d < mind) mind = v[i]->d; } }
    if (maxx <= 8 || maxy <= 8 || minx >= W * 16 || miny >= H * 16) return;                   /* (before the divisions) */
    int a0 = area_of(v0, v1, v2), a1 = area_of(v0, v2, v3), has0 = a0 <= -256 || a0 >= 256, two = a1 <= -256 || a1 >= 256;
    if (!has0) { if (!two) return; const Scr *t = v0; v0 = v2; v2 = t; t = v1; v1 = v3; v3 = t; a0 = a1; two = 0; }     /* (the other one first) */
    u32 r[32], t[9];
    for (int i = 0; i < 32; i++) r[i] = 0;
    planes(v0, v1, v2, a0, t); for (int i = 0; i < 9; i++) r[i] = t[i];
    if (two) { planes(v0, v2, v3, a1, t); for (int i = 0; i < 9; i++) r[17 + i] = t[i]; }
    const Scr *p[4] = {v0, v1, v2, two ? v3 : v0};
    put_pair(r, p, mind, a0 < 0, two && a1 < 0);
}
static void draw(u32 frame) {
    npair = 0; scene(frame);
    if (npair & 7) { for (u32 i = npair & 7; i < 8; i++) ytab[i] = 0x80007FFF; burst(abase + (npair & ~7u), ytab); }
}

#ifndef HOST
static void frame_regs(u32 fb, u32 r, u32 a) {
    reg(0, 5);
    reg(2, 1u << 17 | (W > 512) << 16 | ((H - 1) & 63) << 8 | (H - 1) / 64 << 4 | (W - 1) / 64);
    reg(26, TEX_AT); reg(27, 7 | 6 << 4);                                  /* the texture: 2^7 x 2^6 */
    reg(24, 0); reg(23, CLEAR); reg(28, fb); reg(29, r); reg(31, a);
}
#endif
#ifndef OWN_MAIN                        /* (knot.c has its own) */
#ifdef HOST
/* NAME_host FRAME: "pairs", 32 words a pair, the texture's 4096 words, the background */
int main(int argc, char **argv) {
    u32 frame = strtoul(argv[1], 0, 0); setup(); make_texture();
    rbase = RBASE0; abase = ABASE0; draw(frame);
    printf("%u\n", npair);
    for (u32 i = 0; i < npair * 32; i++) printf("%x\n", mem[RBASE0 + i]);
    for (u32 i = 0; i < 4096; i++) printf("%x\n", mem[TEX_AT + i]);
    printf("%x\n", CLEAR);
    return 0;
}
#else
int main(void) {
    u32 back = FRAME1, set = 0, frame = 0, drawn;
    for (u32 k = 0; k < sizeof knot_ps / 4; k += 8) { u32 w[8]; for (u32 i = 0; i < 8; i++) w[i] = k + i < sizeof knot_ps / 4 ? knot_ps[k + i] : 0; burst(PROG_AT + k, w); }
    program(PROG_AT);
    setup(); make_texture();
    rbase = RBASE0; abase = ABASE0; draw(0); drawn = npair;
    P4(NAME4); nl();
#if BENCH == 1                          /* demo.py bench, prof: the CPU's part alone: a frame's triangles, nothing drawn (the LEDs mark a frame for rvprof.c) */
    for (;;) { IO[133] = frame; draw(frame); set ^= 1; rbase = set ? RBASE1 : RBASE0; abase = set ? ABASE1 : ABASE0; if (!(frame & 15)) { put4('f'); hex(frame); hex(npair); nl(); } frame++; }
#elif BENCH == 2                        /* the GPU's part alone: frame 40's records again and again */
    draw(40); drawn = npair;
    for (;;) { wait_idle(); frame_regs(back, set ? RBASE1 : RBASE0, set ? ABASE1 : ABASE0); reg(1, 4); wait_idle(); reg(1, drawn << 16 | 0x10); reg(1, 8); wait_idle(); if (!(frame & 15)) { put4('f'); hex(frame); hex(drawn); nl(); } frame++; }
#endif
    for (;;) {
        u32 f0, r = set ? RBASE1 : RBASE0, a = set ? ABASE1 : ABASE0, n = drawn;
        while (!(status() & 64) == !back);                                  /* the frame to draw into is not on the screen any more */
        f0 = status();
        wait_idle(); frame_regs(back, r, a); reg(1, 4); wait_idle(); reg(1, n << 16 | 0x10); reg(1, 8);
        set ^= 1; rbase = set ? RBASE1 : RBASE0; abase = set ? ABASE1 : ABASE0;
        draw(frame + 1); drawn = npair;                                     /* the next frame, while this one is drawn */
        wait_idle();
        show(back, f0, frame, n);
        if (!(frame & 63)) { put4('f'); hex(frame); hex(n); nl(); }
        back ^= FRAME1; frame++;
    }
}
#endif
#endif
