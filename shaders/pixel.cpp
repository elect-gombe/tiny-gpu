// The pixel shaders of sim/raster/run_raster.py, for tools/shc
#include "tgpu.h"

// z, u, v, light: planes of the triangle, from its first vertex
INL float at(int k, float x, float y) { return tri(k) + x * tri(k + 1) + y * tri(k + 2); }
INL int plane(int k, float x, float y) { return to_int(at(k, x, y)); }

PIXEL(gtexi)(float x, float y) {
    int z = plane(0, x, y), u = plane(3, x, y), v = plane(6, x, y);
    emit(tex(u, v), z);
}

PIXEL(gdepth)(float x, float y) {
    int z = plane(0, x, y);
    emit(z, z);
}

#ifndef TOON_K0
#define TOON_K0 0x39E7
#define TOON_K1 0x00E3
#endif

// The shade takes 1/4 off, and 1/8 more off green and blue. The light has the threshold taken off already: below 0 is in the shade
INL int shade(int c, int light) {                // light: -16384 .. 16383, so bit 14 is the sign too: one multiply shifts and selects
    int m = mulhu(c, light & 0x4000);
    return c - ((m & TOON_K0) + ((uint)m >> 1 & TOON_K1));
}
INL int shaded(int c) { return c - (((uint)c >> 2 & TOON_K0) + ((uint)c >> 3 & TOON_K1)); }

PIXEL(gtoon)(float x, float y) {
    int z = plane(0, x, y), u = plane(3, x, y), v = plane(6, x, y), light = plane(9, x, y);
    emit(shade(tex(u, v), light), z);
}

// gtoon and a look into a map of depths seen from the light. frame(): how a pixel (X, Y) and its depth get there. With t = 1 / depth, in proportion to the
// eye's distance, its texel's u is t (X UA + UC) + UD, v is t (Y VB + VC) + VD, and its own depth from the light, less a margin, one of t X, t Y and t (AXIS 0, 1, 2:
// what grows most along the light; the host picks it for the frame) times DK, + DD
enum { UD, UC, UA, VD, VC, VB, DD, DK };
#ifndef AXIS
#define AXIS 2
#endif
#define ALL_DARK 0xC700                          // -32768.0's upper half: the setup kernel's mark for a triangle with its three vertices in the shade

PIXEL(gself)(float x, float y, int px, int py) {
    float depth = at(0, x, y);
    int z = to_int(depth), c = tex(plane(3, x, y), plane(6, x, y));
    if (hi(tri(9)) == (int)ALL_DARK) {
        emit(shaded(c), z);
        return;
    }
    int light = plane(9, x, y);
    float t = rcp(depth), p = to_float(px) * t, q = to_float(py) * t;
    int mu = to_int(t * frame(UC) + frame(UD) + p * frame(UA));
    int mv = to_int(t * frame(VC) + frame(VD) + q * frame(VB));
    int md = to_int((AXIS == 0 ? p : AXIS == 1 ? q : t) * frame(DK) + frame(DD));
    emit(shade(c, light | (tex(mu, mv) - md)), z);
}
