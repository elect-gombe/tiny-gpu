/* Bouncing cubes, computed every frame on the chip: rv_pipe.sv does the physics, the rotation, the projection and the triangles' records; the GPU draws them
   at 640 x 480 with cubes_ps.s. No host, no data: the whole demo is this program. docs/cpu-guide.md, docs/gpu-guide.md.
   A byte on the serial line: the picture on the screen is sent ("PIC", frame, pairs, 640 x 480 x 2 bytes), so that it can be compared with the model (cubes.py). */
#ifdef HOST                             /* cubes.py: the same code on the computer, its writes into a file */
#include <stdio.h>
#include <stdlib.h>
typedef unsigned u32;
static void burst(u32 at, const u32 *w);
#else
#include "../gpu.h"
#define UN 180                          /* a serial bit is 6 + 3 * UN cycles: 115200 baud */
#define SDELAY 179
#include "../uart.h"
#endif
#ifndef HOST                            /* (GCC calls it for copies of structures, which are whole words here; there is no C library). Words only: */
void *memcpy(void *d, const void *s, unsigned n) { unsigned *a = d; const unsigned *b = s; for (n >>= 2; n; n--) *a++ = *b++; return d; }   /* byte stores fail on the chip */
#endif
#include "sin.h"
#include "cubes_ps.h"

#define W 640
#define H 480
#define PROG_AT 0x100000u               /* SDRAM words: the shader (a multiple of 1024) */
#define RBASE0 0x40000u                 /* records, 32 words a pair; two sets: the CPU writes one while the GPU draws the other */
#define RBASE1 0x50000u
#define ABASE0 0xE0000u                 /* y table, a word a pair */
#define ABASE1 0xE8000u
#define FRAME1 0x1A0000u
#define NC 14                           /* cubes */
#define ONE 256                         /* world coordinates: 1/256 */

typedef struct { int x, y, z, vx, vy, vz, h, ax, ay, sx, sy; u32 colour; } Cube;
#ifdef HOST
static Cube cube_mem[NC];
#define cubes cube_mem
#else
#define cubes ((Cube *)0x7E0000)        /* not in .bss: the program's image is what the loader has to bring */
#endif

static u32 udiv(u32 n, u32 d) {         /* the core has no division */
    u32 q = 0, r = 0;
    for (int i = 31; i >= 0; i--) { r = r << 1 | (n >> i & 1); if (r >= d) { r -= d; q |= 1u << i; } }
    return q;
}
static int sdiv(int n, int d) { u32 q = udiv(n < 0 ? -n : n, d < 0 ? -d : d); return (n < 0) != (d < 0) ? -(int)q : (int)q; }
/* n / d as the bits of a float (cut, not rounded): the planes of the records */
static u32 fdiv(int n, int d) {
    u32 s = (u32)((n ^ d) < 0) << 31, a = n < 0 ? -n : n, b = d < 0 ? -d : d, m = 0; int e = 127;
    if (!a) return 0;
    while (a >= b << 1) { b <<= 1; e++; }
    while (a < b) { a <<= 1; e--; }
    for (int i = 0; i < 24; i++) { m <<= 1; if (a >= b) { a -= b; m |= 1; } a <<= 1; }
    return s | (u32)e << 23 | (m & 0x7FFFFF);
}
static u32 seed;
static int rnd(int n) { seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return (int)(((seed >> 16) * (u32)n) >> 16); }
static int isin(int a) { a &= 255; int i = a & 63, v = a & 64 ? SIN[64 - i] : SIN[i]; return a & 128 ? -v : v; }      /* a: 256 a turn; -> 1/16384 */

static void init(void) {
    static const unsigned short col[7] = {0xF9A6, 0xFD20, 0xFFE0, 0x2FE5, 0x2D7F, 0x8A3F, 0xF9B6};
    seed = 0x1234567;
    for (int i = 0; i < NC; i++) {
        Cube *c = &cubes[i];
        c->h = 100 + rnd(100); c->x = rnd(8 * ONE) - 4 * ONE; c->y = 2 * ONE + i * 150; c->z = rnd(8 * ONE) - 4 * ONE;
        c->vx = rnd(41) - 20; c->vy = 0; c->vz = rnd(41) - 20; c->ax = rnd(256) << 8; c->ay = rnd(256) << 8; c->sx = rnd(1025) - 512; c->sy = rnd(1025) - 512;
        c->colour = col[i < 7 ? i : i - 7];
    }
}
static void physics(u32 frame) {
    if (udiv(frame, 45) * 45 == frame) { Cube *c = &cubes[rnd(NC)]; c->vy = 90 + rnd(50); c->vx = rnd(61) - 30; c->vz = rnd(61) - 30; c->sx = rnd(2049) - 1024; }
    for (int i = 0; i < NC; i++) {
        Cube *c = &cubes[i]; int r = c->h * 5 >> 2, lim = 6 * ONE - r;
        c->vy -= 5; c->x += c->vx; c->y += c->vy; c->z += c->vz; c->ax += c->sx; c->ay += c->sy;
        if (c->y < r) { c->y = r; if (c->vy < 0) c->vy = -(c->vy * 200 >> 8); c->vx = c->vx * 250 / 256; c->vz = c->vz * 250 / 256; c->sx = c->sx * 240 / 256; c->sy = c->sy * 240 / 256; }
        if (c->x > lim) { c->x = lim; c->vx = -c->vx; } if (c->x < -lim) { c->x = -lim; c->vx = -c->vx; }
        if (c->z > lim) { c->z = lim; c->vz = -c->vz; } if (c->z < -lim) { c->z = -lim; c->vz = -c->vz; }
    }
    for (int i = 0; i < NC; i++) for (int j = i + 1; j < NC; j++) {      /* as balls */
        Cube *a = &cubes[i], *b = &cubes[j]; int dx = a->x - b->x, dy = a->y - b->y, dz = a->z - b->z, rr = (a->h + b->h) * 5 >> 2;
        if (dx >= rr || dx <= -rr || dy >= rr || dy <= -rr || dz >= rr || dz <= -rr) continue;
        int d2 = dx * dx + dy * dy + dz * dz;
        if (d2 >= rr * rr || d2 == 0) continue;
        int dot = (a->vx - b->vx) * dx + (a->vy - b->vy) * dy + (a->vz - b->vz) * dz;
        if (dot >= 0) continue;
        int k = sdiv(dot * 256, d2), px = dx * k / 256, py = dy * k / 256, pz = dz * k / 256;
        a->vx -= px; a->vy -= py; a->vz -= pz; b->vx += px; b->vy += py; b->vz += pz;
        a->sy = rnd(1025) - 512; b->sx = rnd(1025) - 512;
    }
}

/* ---- the camera: 7 up, 14 back, looking 25 degrees down; focal length 560 pixels */
#define CS 14849                        /* cos, sin of 25 degrees, 1/16384 */
#define SN 6924
typedef struct { int x, y, d; } Scr;    /* 1/16 pixel; depth 0 (near) .. 65535 */
static void camera(const int *p, int *c) {
    int y = p[1] - 7 * ONE, z = p[2] + 14 * ONE;
    c[0] = p[0]; c[1] = (y * CS + z * SN) >> 14; c[2] = (z * CS - y * SN) >> 14;
}
static Scr project(const int *c) {
    Scr s; int z = c[2] < 4 * ONE ? 4 * ONE : c[2];
    s.x = W * 8 + sdiv(c[0] * 8960, z); s.y = H * 8 - sdiv(c[1] * 8960, z);
    s.d = 65535 - (int)udiv(8 * ONE * 65535u, z); if (s.d < 16) s.d = 16; if (s.d > 65000) s.d = 65000;
    return s;
}

/* ---- records */
static u32 rbase, abase, npair, ytab[8];
static void y_word(u32 w) { ytab[npair & 7] = w; npair++; if (!(npair & 7)) burst(abase + npair - 8, ytab); }
static int plane(const Scr *a, const Scr *b, const Scr *c, u32 *t, u32 colour) {      /* t: the triangle's 4 numbers -> its area's sign; -1: no area */
    int x1 = b->x - a->x, y1 = b->y - a->y, z1 = b->d - a->d, x2 = c->x - a->x, y2 = c->y - a->y, z2 = c->d - a->d, area = x1 * y2 - y1 * x2;
    if (area > -256 && area < 256) return -1;
    t[0] = fdiv(a->d - 32768, 1); t[1] = fdiv(z1 * y2 - z2 * y1, area); t[2] = fdiv(z2 * x1 - z1 * x2, area); t[3] = colour;
    return area < 0;
}
/* a pair of triangles (v0 v1 v2), (v0 v2 v3): one record of 32 words */
static void quad(const Scr *v, u32 colour) {
    u32 r[32], t[4];
    for (int i = 0; i < 32; i++) r[i] = 0;
    int minx = v[0].x, maxx = v[0].x, miny = v[0].y, maxy = v[0].y, mind = v[0].d;
    for (int i = 1; i < 4; i++) { if (v[i].x < minx) minx = v[i].x; if (v[i].x > maxx) maxx = v[i].x; if (v[i].y < miny) miny = v[i].y; if (v[i].y > maxy) maxy = v[i].y; if (v[i].d < mind) mind = v[i].d; }
    if (maxx <= 8 || maxy <= 8 || minx >= W * 16 || miny >= H * 16) return;
    int s0 = plane(&v[0], &v[1], &v[2], r, colour), s1 = plane(&v[0], &v[2], &v[3], t, colour);
    if (s0 < 0) return;
    int two = s1 >= 0;
    if (two) { r[17] = t[0]; r[18] = t[1]; r[19] = t[2]; r[20] = t[3]; }
    r[12] = (u32)(mind - 2 - 32768) & 0xFFFF; r[12] |= (u32)s0 << 31 | (u32)(two ? s1 : 0) << 30;
    for (int i = 0; i < 4; i++) { const Scr *p = &v[i == 3 && !two ? 0 : i]; r[13 + i] = (p->x & 0xFFFF) | (u32)p->y << 16; }
    for (int i = 0; i < 4; i++) burst(rbase + npair * 32 + i * 8, r + i * 8);
    if (minx < 0) minx = 0; if (miny < 0) miny = 0; if (maxx > 1023 * 16) maxx = 1023 * 16; if (maxy > 1023 * 16) maxy = 1023 * 16;
    y_word((u32)((maxy - 8) & 0xFC00) << 16 | (u32)((maxx - 8) & 0xFC00) << 10 | (miny & 0xFC00) | (minx & 0xFC00) >> 6);
}

static u32 shade(u32 c, int b) { return ((c >> 11) * b >> 5) << 11 | (((c >> 5 & 63) * b >> 5) << 5) | ((c & 31) * b >> 5); }
static void scene(void) {
    npair = 0;
    for (int i = 0; i < 6; i++) for (int j = 0; j < 6; j++) {             /* the floor */
        Scr v[4];
        for (int k = 0; k < 4; k++) {
            int p[3] = {(i - 3 + (k == 1 || k == 2)) * 2 * ONE, 0, (j - 3 + (k >= 2)) * 2 * ONE}, c[3];
            camera(p, c); v[k] = project(c);
        }
        quad(v, (i + j) & 1 ? 0x6B4D : 0x4208);
    }
    static const unsigned char face[6][4] = {{1, 3, 7, 5}, {0, 4, 6, 2}, {2, 6, 7, 3}, {0, 1, 5, 4}, {4, 5, 7, 6}, {0, 2, 3, 1}};
    for (int n = 0; n < NC; n++) {
        Cube *q = &cubes[n];
        int a = q->ax >> 8, b = q->ay >> 8, sa = isin(a), ca = isin(a + 64), sb = isin(b), cb = isin(b + 64);
        int e[3][3] = {{cb, 0, -sb}, {sb * sa >> 14, ca, cb * sa >> 14}, {sb * ca >> 14, -sa, cb * ca >> 14}};      /* the cube's axes, 1/16384 */
        int cam[8][3], nw[6], vis[6]; Scr s[8];
        for (int k = 0; k < 8; k++) {
            int p[3], pos[3] = {q->x, q->y, q->z};
            for (int d = 0; d < 3; d++) p[d] = pos[d] + ((k & 1 ? e[0][d] : -e[0][d]) + (k & 2 ? e[1][d] : -e[1][d]) + (k & 4 ? e[2][d] : -e[2][d])) * q->h / 16384;
            camera(p, cam[k]); s[k] = project(cam[k]);
        }
        for (int f = 0; f < 6; f++) {
            int ax = f >> 1, sg = f & 1 ? -1 : 1, nx = sg * e[ax][0], ny = sg * e[ax][1], nz = sg * e[ax][2];
            int ncam[3] = {nx, (ny * CS + nz * SN) >> 14, (nz * CS - ny * SN) >> 14}, dot = 0, lit;
            for (int d = 0; d < 3; d++) dot += (ncam[d] >> 6) * ((cam[face[f][0]][d] + cam[face[f][2]][d]) >> 1);
            vis[f] = dot < 0;
            lit = (-nx * 6000 + ny * 13000 - nz * 8000) >> 14;                                 /* the light's direction */
            nw[f] = 12 + (lit > 0 ? lit * 20 >> 14 : 0);
        }
        for (int f = 0; f < 6; f++) if (vis[f]) {
            Scr v[4]; for (int k = 0; k < 4; k++) v[k] = s[face[f][k]];
            quad(v, shade(q->colour, nw[f] > 32 ? 32 : nw[f]));
        }
    }
    if (npair & 7) { for (u32 i = npair & 7; i < 8; i++) ytab[i] = 0x80007FFF; burst(abase + (npair & ~7u), ytab); }
}
#define CLEAR 0x1127                    /* the background */

#ifdef HOST
static u32 mem[1 << 21];
static void burst(u32 at, const u32 *w) { for (int i = 0; i < 8; i++) mem[at + i] = w[i]; }
/* cubes FRAME: the records of that frame -> "pairs", then 32 words a pair */
int main(int argc, char **argv) {
    u32 want = strtoul(argv[1], 0, 0); init();
    for (u32 f = 1; f <= want; f++) physics(f);
    rbase = RBASE0; abase = ABASE0; scene();
    printf("%u\n", npair);
    for (u32 i = 0; i < npair * 32; i++) printf("%x\n", mem[RBASE0 + i]);
    return 0;
}
#else
static void frame_regs(u32 fb, u32 r, u32 a) {
    reg(0, 5);                                                             /* raster mode; a warp starts with R1, R2 and F0, F1 */
    reg(2, 1u << 17 | (W > 512) << 16 | ((H - 1) & 63) << 8 | (H - 1) / 64 << 4 | (W - 1) / 64);      /* the picture's size */
    reg(24, 0); reg(23, CLEAR); reg(28, fb); reg(29, r); reg(31, a);
}
static void send(u32 at, u32 frame, u32 n) {
    P4("PIC "); hex(frame); hex(n); nl();
    for (u32 y = at; y < at + H * 512; y += 512) for (u32 x = y; x < y + W / 2; x += 8) {
        IO[131] = x; for (int i = 0; i < 8; i++) { u32 w = IO[136 + i]; for (int k = 0; k < 4; k++, w >>= 8) put(w); }
    }
}
int main(void) {
    u32 back = FRAME1, set = 0, frame = 0, drawn_n;
    { u32 w[8]; for (u32 k = 0; k < 8; k++) w[k] = k < sizeof cubes_ps / 4 ? cubes_ps[k] : 0; burst(PROG_AT, w); }
    ctrl(0, 1); ctrl(6, PROG_AT); ctrl(0, 0);                              /* where the shader is (written while the GPU is in reset) */
    init(); rbase = RBASE0; abase = ABASE0; scene(); drawn_n = npair;
    P4("cube"); nl();
    for (;;) {
        u32 f0, r = set ? RBASE1 : RBASE0, a = set ? ABASE1 : ABASE0, n = drawn_n;
        while (!(status() & 64) == !back);                                  /* the frame to draw into is not on the screen any more */
        f0 = status();
        wait_idle(); frame_regs(back, r, a); reg(1, 4); wait_idle(); reg(1, n << 16 | 0x10); reg(1, 8);
        set ^= 1; rbase = set ? RBASE1 : RBASE0; abase = set ? ABASE1 : ABASE0;
        physics(frame + 1); scene(); drawn_n = npair;                       /* the next frame, while this one is drawn */
        wait_idle();
        while ((int)(status() ^ f0) >= 0);                                  /* 1/30 s a frame at the most (bit 31: the screen's fields) */
        IO[134] = back >> 16 | 32;                                          /* show it (32: 640 wide) */
        if (!(status() & 128)) {
            for (u32 q = 0; q < 1000000; q++) if (!(status() & 128)) q = 0;      /* 0.1 s of silence first: the board's USB bridge loses bytes when both ways are busy */
            send(back, frame, n);
        }
        if (!(frame & 63)) { put4('f'); hex(frame); hex(n); nl(); }
        back ^= FRAME1; frame++;
    }
}
#endif
