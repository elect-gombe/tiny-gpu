/* A MikuMikuDance model (about 22 thousand triangles, textured) that turns, at 640 x 480. The GPU makes the triangles (model_vs.s, model_setup.s); the CPU gives
   the turn. The model is not in the repository: mesh.py turns a .pmd file into model_data.h and model.blob, which the program takes over the serial line after it
   has started. No lighting: the colours of the model's own pictures. docs/demos.md */
#include "model_data.h"                 /* NVERT, NQUAD */
#ifdef DRAGON                           /* dragon.cpp: a mesh without a texture, lit by a picture of a ball */
#define NAME4 "drgn"
#else
#define NAME4 "modl"
#endif
#define CLEAR 0x2126
#define FRAME1 0x40000u
#define TEX_AT 0x90000u
#define TEX_LOG gpu::log2_size(8, 8)
#define DATA_AT 0xA0000u                /* (the layout: docs/demos.md; the addresses are in model_vs.s, dragon_vs.s, model_setup.s too) */
#define RREC 0x110000u
#define YTAB 0x104000u
#define VCHUNKS ((NVERT + 511) / 512)
#define QCHUNKS ((NQUAD + 511) / 512)
#define NPROG 2
#define NLAUNCH (VCHUNKS + QCHUNKS)
#define NPAIR NQUAD
#include "gpusetup.h"
#include "model_gpu.h"
#ifdef DRAGON
#define VS dragon_vs
#else
#define VS model_vs
#endif
#define QUADS_AT 0xC0000u
#define FRONT 1                         /* which sign of the area is a face seen from the front */
#define PAD8(n) (((n) + 7u) & ~7u)

static u32 texel(int x, int y) { (void)x; (void)y; return 0; }          /* (the texture comes with the model) */
static const Program programs[NPROG] = {{VS, sizeof VS / 4}, {model_setup, sizeof model_setup / 4}};

#ifndef HOST
/* a byte from the serial line: bootser.S's loop, cycle for cycle (115200 baud on rv_pipe.sv) */
static __attribute__((noinline)) u32 recv(void) {
    u32 w = 0, t, n, d; volatile u32 *p = &IO[0];
    __asm__ volatile("1: lw %1, 0(%4)\n andi %1, %1, 128\n bnez %1, 1b\n li %2, 10\n li %3, 90\n j 3f\n2: lw %3, 0(%4)\n andi %3, %3, 128\n srli %1, %1, 1\n or %1, %1, %3\n li %3, 179\n"
                     "3: addi %3, %3, -1\n bnez %3, 3b\n addi %2, %2, -1\n bnez %2, 2b" : "=r"(w), "=&r"(t), "=&r"(n), "=&r"(d) : "r"(p));
    return t;
}
static void receive(u32 at, u32 n) {    /* n words (a multiple of 8), highest byte first */
    for (u32 i = 0; i < n; i += 8) {
        u32 w[8];
        for (int k = 0; k < 8; k++) { u32 v = 0; for (int b = 0; b < 4; b++) v = v << 8 | recv(); w[k] = v; }
        burst(at + i, w);
    }
}
#endif
static Job jobs[NLAUNCH];
static void setup(void) {
    for (int l = 0; l < VCHUNKS; l++) jobs[l] = {0, u32(l == VCHUNKS - 1 ? NVERT - 512 * l : 512)};
    for (int l = 0; l < QCHUNKS; l++) jobs[VCHUNKS + l] = {1, u32(l == QCHUNKS - 1 ? NQUAD - 512 * l : 512)};
#ifndef HOST
    u32 none[8]; for (int i = 0; i < 8; i++) none[i] = NOLINES;
    for (u32 i = NQUAD & ~7u; i < NQUAD; i += 8) burst(YTAB + i, none);    /* the last 8 words of the y table: the ones past NQUAD stay empty */
#ifndef REEL
    P4("load"); nl();
    for (u32 m = 0; m != 0x253;) m = (m << 8 | recv()) & 0xFFFF;
    receive(DATA_AT, PAD8(NVERT * 4)); receive(QUADS_AT, PAD8(NQUAD * 2)); receive(TEX_AT, 32768);
#endif
#endif
}
static void cpu_pairs(u32 frame) { (void)frame; }
static void prepare(u32 frame, u32 c[NLAUNCH][16]) {
    int ca = isin(frame + 64), sa = isin(frame);
    Recip one = recip(16384);
    for (int l = 0; l < VCHUNKS; l++) {
        u32 *k = c[l];
        k[0] = k[8] = over(ca, &one); k[2] = over(sa, &one); k[6] = over(-sa, &one); k[4] = itof(1);
        k[9] = itof(9 * ONE); k[10] = itof(8960); k[11] = itof(W * 8); k[12] = itof(H * 8); k[13] = itof(-4 * ONE * 65535); k[14] = itof(242); k[15] = l * 512;
    }
    for (int l = 0; l < QCHUNKS; l++) { u32 *k = c[VCHUNKS + l]; k[3] = l * 512; k[4] = itof(FRONT); }
}
#include "gpumain.h"
