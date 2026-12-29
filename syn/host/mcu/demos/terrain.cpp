/* A flight over hills and lakes (after three.js's webgl_geometry_terrain). The colour of a pixel is one texture read: along u the kind of ground (water, grass,
   rock, snow; each a ramp of light), along v how far away (into the sky's colour). No host, no data. docs/demos.md */
#define NX 31                           /* cells across: 32 points a row */
#define NZ 24                           /* cells into the distance */
#define NAME4 "terr"
#define CLEAR 0x9E1B                    /* the sky at the horizon: (158, 194, 222) */
#define NPROG 2
#define NLAUNCH 2
#define NPAIR (32 * NZ)
#include "gpusetup.h"
#include "terrain_gpu.h"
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
static const Program programs[NPROG] = {{terrain_vs, sizeof terrain_vs / 4}, {terrain_setup, sizeof terrain_setup / 4}};
static Job jobs[NLAUNCH] = {{0, 32 * (NZ + 1)}, {1, 32 * NZ}};
static void setup(void) {}
static void cpu_pairs(u32 frame) { (void)frame; }
/* the frame's heights (one more row and column than points, for the light), the ripples, where the grid lies from the eye */
static void prepare(u32 frame, u32 c[NLAUNCH][16]) {
    int go = frame * 96, iz0 = go >> 9, zfrac = go & (CELL - 1);                          /* 96 / 256 of a unit a frame */
    int sway = isin(frame) * 3 >> 7, ix0 = (sway >> 9) - 16, xfrac = sway & (CELL - 1);   /* to the sides: +- 1.5 cells */
    u32 w[8];
    for (int j = 0; j <= NZ + 1; j++) for (int i = 0; i < 40; i += 8) {
        for (int k = 0; k < 8; k++) w[k] = height(ix0 + i + k, iz0 + j);
        burst(DATA_AT + 64 * j + i, w);
    }
    for (int i = 0; i < 32; i += 8) {
        for (int k = 0; k < 8; k++) w[k] = isin((ix0 + i + k) * 37 + frame * 9) >> 12;
        burst(DATA_AT + 2048 + i, w);
        for (int k = 0; k < 8; k++) w[k] = isin((iz0 + i + k) * 51 + frame * 7) >> 12;
        burst(DATA_AT + 2112 + i, w);
    }
    c[0][0] = itof(CELL * 2 - zfrac); c[0][1] = itof(-16 * CELL - xfrac); c[0][2] = itof(CELL); c[0][3] = itof(W * 10); c[0][4] = itof(W * 8);
    c[0][5] = itof(H * 10 / 3); c[0][6] = itof(9 * ONE); c[0][7] = itof(-3 * ONE * 65535); c[0][8] = itof(32767);
}
#include "gpumain.h"
