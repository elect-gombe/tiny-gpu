// The same computation as the hand-written programs, step by step: what tools/shc/compare.py measures the compiler with
// The pixel shaders of sim/raster/run_raster.py, for tools/shc
#include "tgpu.h"

// z, u, v: planes of the triangle, from its first vertex
INL int plane(int k, float x, float y) { return to_int(tri(k) + x * tri(k + 1) + y * tri(k + 2)); }

PIXEL(gtexi)(float x, float y) {
    int z = plane(0, x, y), u = plane(3, x, y), v = plane(6, x, y);
    emit(tex(u, v), z);
}

PIXEL(gdepth)(float x, float y) {
    int z = plane(0, x, y);
    emit(z, z);
}

#ifndef TOON_THR
#define TOON_THR 1638
#define TOON_K0 0x39E7
#define TOON_K1 0x00E3
#endif

INL int shade(int c, int dark) {                 // 1/4 off, 1/8 more off green and blue
    int off = ((uint)c >> 2 & TOON_K0) + ((uint)c >> 3 & TOON_K1);
    return c - off * dark;
}

PIXEL(gtoon)(float x, float y) {
    int z = plane(0, x, y), u = plane(3, x, y), v = plane(6, x, y), light = plane(9, x, y);
    emit(shade(tex(u, v), below(light, TOON_THR)), z);
}

// gtoon and a look into a map of depths seen from the light; the numbers of the frame as run_raster.py SELF_C has them, and G, UD, VD, DD in registers
enum { UC, UA, VC, VA, VB, DC, DA, DB };
#ifdef SELF
PIXEL(gself)(float x, float y, int px, int py) {
    int z = plane(0, x, y), u = plane(3, x, y), v = plane(6, x, y), light = plane(9, x, y);
    int c = tex(u, v);
    float X = to_float(px), Y = to_float(py);
    float t = rcp(to_float(z) + bits(G));        // back to the eye's distance
    int mu = to_int((X * frame(UA) + frame(UC)) * t + bits(UD));
    int mv = to_int((X * frame(VA) + frame(VC) + Y * frame(VB)) * t + bits(VD));
    int md = to_int((X * frame(DA) + frame(DC) + Y * frame(DB)) * t + bits(DD));
    int dark = below(light, TOON_THR) | below(tex(mu, mv), md);
    emit(shade(c, dark), z);
}
#endif
