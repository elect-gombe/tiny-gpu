/* A field of balls that moves in waves (after three.js's webgl_points_waves). A ball is a hexagon, turned to the eye, with a lit ball's picture from the texture;
   its numbers are known without the planes' divisions, but for one. No host, no data. docs/demos.md */
#define NX 28
#define NZ 26
#define NAME4 "wave"
#define CLEAR 0x0844
#define NPROG 1
#define NLAUNCH 2
#define NPAIR (2 * 32 * NZ)
#include "gpusetup.h"
#include "waves_gpu.h"
static u32 texel(int x, int y) {        /* u 0 .. 63: a ball lit from up left; u 64 ..: the same in another colour */
    int nx = ((x & 63) - 32) * 546, ny = (32 - y) * 546, r2 = (nx >> 7) * (nx >> 7) + (ny >> 7) * (ny >> 7), nz = r2 < 16384 ? root((u32)(16384 - r2) << 14) : 0;
    int dif = (-nx * 8500 + ny * 10500 + nz * 9400) >> 14; if (dif < 0) dif = 0;
    int h = (-nx * 5200 + ny * 6400 + nz * 14100) >> 14; if (h < 0) h = 0; if (h > 16384) h = 16384;
    for (int k = 0; k < 5; k++) h = h * h >> 14;
    int s = h * 230 >> 14;
    return x < 64 ? rgb(10 + (dif * 40 >> 14) + s, 40 + (dif * 150 >> 14) + s, 90 + (dif * 165 >> 14) + s) : rgb(90 + (dif * 165 >> 14) + s, 30 + (dif * 100 >> 14) + s, 60 + (dif * 60 >> 14) + s);
}
static const Program programs[NPROG] = {{waves_vs, sizeof waves_vs / 4}};
static Job jobs[NLAUNCH] = {{0, 32 * NZ}, {0, 32 * NZ}};     /* the upper halves, the lower */
static void setup(void) {}
static void cpu_pairs(u32 frame) { (void)frame; }
/* the camera: 9 up, looking 27 degrees down, 18 back */
#define CS 14598
#define SN 7438
static void prepare(u32 frame, u32 c[NLAUNCH][16]) {
    u32 w[8];
    for (int i = 0; i < 32; i += 8) {
        for (int k = 0; k < 8; k++) w[k] = isin((i + k) * 18 + frame * 5);
        burst(DATA_AT + i, w);
        for (int k = 0; k < 8; k++) w[k] = isin((i + k) * 26 + frame * 7);
        burst(DATA_AT + 32 + i, w);
    }
    int turn = isin(frame >> 1) >> 9;
    Recip q = recip(16384);
    for (int h = 0; h < 2; h++) {
        u32 *k = c[h];
        k[0] = itof(h ? -1 : 1); k[1] = over(isin(turn + 64), &q); k[2] = over(isin(turn), &q); k[3] = itof(18 * ONE); k[4] = itof(-9 * ONE);
        k[5] = over(CS, &q); k[6] = over(SN, &q); k[7] = itof(600 * 16); k[8] = itof(W * 8); k[9] = itof(H * 8); k[10] = itof(-3 * ONE * 65535); k[11] = itof(32767);
        k[12] = h * 32 * NZ;
    }
}
#include "gpumain.h"
