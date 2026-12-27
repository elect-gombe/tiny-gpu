/* A field of balls that moves in waves (after three.js's webgl_points_waves). A ball is a hexagon, turned to the eye, with a lit ball's picture from the texture;
   its numbers are known without the planes' divisions, but for one. No host, no data. docs/demos.md */
#define NAME4 "wave"
#define CLEAR 0x0844
#include "raster.h"
#define NX 28
#define NZ 26
static u32 texel(int x, int y) {        /* u 0 .. 63: a ball lit from up left; u 64 ..: the same in another colour */
    int nx = ((x & 63) - 32) * 546, ny = (32 - y) * 546, r2 = (nx >> 7) * (nx >> 7) + (ny >> 7) * (ny >> 7), nz = r2 < 16384 ? root((u32)(16384 - r2) << 14) : 0;
    int dif = (-nx * 8500 + ny * 10500 + nz * 9400) >> 14; if (dif < 0) dif = 0;
    int h = (-nx * 5200 + ny * 6400 + nz * 14100) >> 14; if (h < 0) h = 0; if (h > 16384) h = 16384;
    for (int k = 0; k < 5; k++) h = h * h >> 14;
    int s = h * 230 >> 14;
    return x < 64 ? rgb(10 + (dif * 40 >> 14) + s, 40 + (dif * 150 >> 14) + s, 90 + (dif * 165 >> 14) + s) : rgb(90 + (dif * 165 >> 14) + s, 30 + (dif * 100 >> 14) + s, 60 + (dif * 60 >> 14) + s);
}
static void setup(void) {}
static void ball(int cx, int cy, int d, int r, int tex) {          /* r: in 1/16 pixel; tex: u of the picture's middle, texels */
    static const short cs[6][2] = {{256, 0}, {128, -222}, {-128, -222}, {-256, 0}, {-128, 222}, {128, 222}};
    Scr p[6];
    for (int i = 0; i < 6; i++) { p[i].x = cx + (cs[i][0] * r >> 8); p[i].y = cy + (cs[i][1] * r >> 8); }
    if (p[0].x <= 8 || p[3].x >= W * 16 || p[1].y >= H * 16 || p[4].y <= 8 || r < 20) return;
    u32 step = fdiv(30 * 256, r);                                          /* the picture's 30 texels over r */
    u32 zero = 0, depth = itof(d - 32768);
    for (int half = 0; half < 2; half++) {                                 /* the upper and the lower half: a pair of triangles each */
        const Scr *q[4] = {&p[0], &p[1], &p[2], &p[3]};
        if (half) { q[0] = &p[3]; q[1] = &p[4]; q[2] = &p[5]; q[3] = &p[0]; }
        u32 rec[32];
        for (int i = 0; i < 32; i++) rec[i] = 0;
        int u0 = (tex << 8) + (half ? -30 * 256 : 30 * 256), v0 = 32 << 8;             /* at the half's first corner */
        for (int t = 0; t < 2; t++) {
            u32 *n = rec + (t ? 17 : 0);
            n[0] = depth; n[1] = zero; n[2] = zero; n[3] = itof(u0); n[4] = step; n[5] = zero; n[6] = itof(v0); n[7] = zero; n[8] = step;
        }
        put_pair(rec, q, d, area_of(q[0], q[1], q[2]) < 0, area_of(q[0], q[2], q[3]) < 0);
    }
}
/* the camera: 9 up, looking 27 degrees down */
#define CS 14598
#define SN 7438
static void scene(u32 frame) {
    int turn = isin(frame >> 1) >> 9, ca = isin(turn + 64), sa = isin(turn);
    for (int j = 0; j < NZ; j++) for (int i = 0; i < NX; i++) {
        int gx = (i * 2 - NX + 1) * 150, gz = (j * 2 - NZ + 1) * 150;                    /* 1/256 */
        int wave = isin(i * 18 + frame * 5) + isin(j * 26 + frame * 7);
        int y = wave >> 7;                                                                /* +- 1 */
        int x = (gx * ca + gz * sa) >> 14, z = (gz * ca - gx * sa) >> 14;
        int yy = y - 9 * ONE, zz = z + 18 * ONE;
        int cy = (yy * CS + zz * SN) >> 14, cz = (zz * CS - yy * SN) >> 14;
        if (cz < 4 * ONE) continue;
        int sx = W * 8 + sdiv(x * (600 * 16), cz), sy = H * 8 - sdiv(cy * (600 * 16), cz);
        int d = 65535 - (int)udiv(3 * ONE * 65535u, cz);
        int rad = 90 + (wave >> 9);                                                       /* 1/256: the crests are bigger */
        ball(sx, sy, d, sdiv(rad * (600 * 16), cz), wave > 12000 ? 96 : 32);
    }
}
