/* The CPU's float unit on the board (FPU=1 RVP=1 mk.sh): a check sum over many results ("sum", what rvf.py sum says) and how many frames of a small simulation (32 strings of 6 points that hang
   and bump into 4 balls) it does in 64 fields of the screen, 1.07 s ("sim"). Without FPU=1 it needs a library of soft floats and runs only the simulation. Prints both again and again */
#include "gpu.h"
#include "uart.h"
#include "fmath.h"
#define C 32
#define N 6
typedef struct { float x, y, z; } v3;
static v3 p[C][N], o[C][N]; static float len[C][N]; static v3 ball[4]; static float rad[4];
static __attribute__((noinline)) void integrate(void) { for (int c = 0; c < C; c++) for (int i = 1; i < N; i++) { v3 *a = &p[c][i], *b = &o[c][i], t = *a; a->x += (a->x - b->x) * .97f; a->y += (a->y - b->y) * .97f - .01f; a->z += (a->z - b->z) * .97f; *b = t; } }
static __attribute__((noinline)) void limits(void) {
    for (int c = 0; c < C; c++) for (int i = 1; i < N; i++) {
        v3 *a = &p[c][i - 1], *b = &p[c][i]; float x = b->x - a->x, y = b->y - a->y, z = b->z - a->z, d = x * x + y * y + z * z, k = (len[c][i] * rsqrt(d, 2) - 1.f) * (i == 1 ? 1.f : .5f);
        b->x += x * k; b->y += y * k; b->z += z * k; if (i > 1) { a->x -= x * k; a->y -= y * k; a->z -= z * k; }
    }
}
static __attribute__((noinline)) void hits(void) {
    for (int c = 0; c < C; c++) for (int i = 1; i < N; i++) for (int k = 0; k < 4; k++) {
        v3 *b = &p[c][i]; float x = b->x - ball[k].x, y = b->y - ball[k].y, z = b->z - ball[k].z, d = x * x + y * y + z * z;
        if (d < rad[k] * rad[k]) { float s = rad[k] * rsqrt(d, 2) - 1.f; b->x += x * s; b->y += y * s; b->z += z * s; }
    }
}
static void start(void) {
    for (int c = 0; c < C; c++) for (int i = 0; i < N; i++) { p[c][i].x = o[c][i].x = (float)c * .1f; p[c][i].y = o[c][i].y = (float)-i * .3f; p[c][i].z = o[c][i].z = (float)i * .05f; len[c][i] = .3f; }
    for (int k = 0; k < 4; k++) { ball[k].x = (float)k; ball[k].y = -1.f; ball[k].z = .2f; rad[k] = .3f; }
}
#ifdef __riscv_flen
static u32 h, r;
static u32 rnd(void) { r ^= r << 13; r ^= r >> 17; r ^= r << 5; return r; }
static float num(void) { fbits v; u32 x = rnd(); v.u = (x & 0x807FFFFF) | ((x >> 24 & 31) + 112) << 23; return v.f; }
static void add(u32 v) { h = (h << 5 | h >> 27) + v; }
#define OP(...) ({ float d; __asm__(__VA_ARGS__ : "=f"(d) : "f"(a), "f"(b), "f"(c)); fbits v; v.f = d; add(v.u); })
#define OI(...) ({ u32 d; __asm__(__VA_ARGS__ : "=r"(d) : "f"(a), "f"(b)); add(d); })
static __attribute__((noinline)) u32 sum(void) {
    h = 0; r = 1;
    for (int i = 0; i < 4096; i++) {
        float a = num(), b = num(), c = num();
        OP("fadd.s %0, %1, %2"); OP("fsub.s %0, %1, %2"); OP("fmul.s %0, %1, %2"); OP("fmadd.s %0, %1, %2, %3"); OP("fnmsub.s %0, %1, %2, %3"); OP("fsgnjx.s %0, %1, %2");
        OI("flt.s %0, %1, %2"); OI("fle.s %0, %1, %2"); OI("fcvt.w.s %0, %1, rtz"); { float d = (float)(int)rnd(); fbits v; v.f = d; add(v.u); }
    }
    return h;
}
#endif
static u32 f, fields;
static void tick(void) { u32 g = status() >> 31; if (g != f) { f = g; fields++; } }       /* (often enough to see every field) */
int main(void) {
    start();
    for (;;) {
#ifdef __riscv_flen
        P4("sum "); hex(sum());
#endif
        u32 n = 0; f = status() >> 31; while (status() >> 31 == f); f ^= 1; fields = 0;
        while (fields < 64) { integrate(); tick(); for (int r = 0; r < 4; r++) { limits(); tick(); } hits(); tick(); n++; }
        P4(" sim"); hex(n); nl();
    }
}
