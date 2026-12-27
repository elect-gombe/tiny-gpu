/* A flight over hills and lakes (after three.js's webgl_geometry_terrain). The colour of a pixel is one texture read: along u the kind of ground (water, grass,
   rock, snow; each a ramp of light), along v how far away (into the sky's colour). No host, no data. docs/demos.md */
#define NAME4 "terr"
#define CLEAR 0x9E1B                    /* the sky at the horizon: (158, 194, 222) */
#include "raster.h"
#define NX 32                           /* cells across */
#define NZ 24                           /* cells into the distance */
#define CELL (2 * ONE)
#define WATER 170
static u32 texel(int x, int y) {        /* x: ground * 32 + light 4 .. 27; y: 0 near .. 63 far */
    static const unsigned char base[4][3] = {{40, 100, 170}, {90, 150, 55}, {140, 115, 90}, {235, 240, 250}};
    const unsigned char *c = base[x >> 5]; int l = (x & 31) * 2 + 36, f = y < 12 ? 0 : (y - 12) * 5;    /* l: 64 is the base colour; f: of 256 into the sky */
    if (f > 256) f = 256;
    int r = c[0] * l >> 6, g = c[1] * l >> 6, b = c[2] * l >> 6;
    return rgb(r + ((158 - r) * f >> 8), g + ((194 - g) * f >> 8), b + ((222 - b) * f >> 8));
}
static int height(int ix, int iz) {     /* in 1/256, of the grid's point */
    int h = isin(ix * 17 + iz * 7) + isin(iz * 19 - ix * 5) + (isin(ix * 43 + 40) * isin(iz * 37) >> 14) + (isin(ix * 71 - iz * 59) >> 2);
    h = (h >> 6) + 190; return h > 0 ? h + (h * h >> 11) : h + 170;             /* 1/16384 -> 1/256; peaks sharper */
}
#ifdef HOST
static Scr grid_mem[NZ + 1][NX + 1]; static int kind_mem[NZ + 1][NX + 1];
#define grid grid_mem
#define kind kind_mem
#else
#define grid ((Scr (*)[NX + 1])0x7C0000)    /* not in .bss: the program's image is what the loader has to bring */
#define kind ((int (*)[NX + 1])0x7D0000)
#endif
static void setup(void) {}
static void scene(u32 frame) {
    int go = frame * 96, iz0 = go >> 9, zfrac = go & (CELL - 1);                          /* 96 / 256 of a unit a frame */
    int sway = isin(frame) * 3 >> 7, ix0 = sway >> 9, xfrac = sway & (CELL - 1);          /* to the sides: +- 1.5 cells */
    for (int j = 0; j <= NZ; j++) {
        int z = CELL * 2 + j * CELL - zfrac;
        for (int i = 0; i <= NX; i++) {
            int ix = ix0 + i - NX / 2, iz = iz0 + j, h = height(ix, iz), hx = height(ix + 1, iz), hz = height(ix, iz + 1), wet = h < WATER;
            Scr *s = &grid[j][i];
            int y = wet ? WATER : h, x = (i - NX / 2) * CELL - xfrac, light;
            s->x = W * 8 + sdiv(x * (400 * 16), z); s->y = 100 * 16 - sdiv((y - 9 * ONE) * (400 * 16), z);
            s->d = 65535 - (int)udiv(3 * ONE * 65535u, z);
            if (wet) light = 13 + ((isin(ix * 37 + frame * 9) + isin(iz * 51 + frame * 7)) >> 12);
            else light = 13 + ((h - hx) >> 3) + ((h - hz) >> 4);
            light = light < 0 ? 0 : light > 23 ? 23 : light;
            kind[j][i] = wet ? 0 : h < 560 ? 1 : h < 900 ? 2 : 3;
            s->u = light; int far = (z - 16 * ONE) >> 7; s->v = (far < 0 ? 0 : far > 62 ? 62 : far) << 8;
        }
    }
    for (int j = NZ - 1; j >= 0; j--) for (int i = 0; i < NX; i++) {
        Scr v[4] = {grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]};
        int k = kind[j][i]; if (kind[j][i + 1] > k) k = kind[j][i + 1]; if (kind[j + 1][i] > k) k = kind[j + 1][i]; if (kind[j + 1][i + 1] > k) k = kind[j + 1][i + 1];   /* one kind of ground a quad */
        for (int c = 0; c < 4; c++) v[c].u = (k * 32 + 4 + v[c].u) << 8;
        quad(&v[0], &v[1], &v[2], &v[3]);
    }
}
