// The shaders of syn/host/mcu/demos/waves.cpp. The pixel shader is knot_ps.
#include "demos.h"

// a half of the ball q (row q >> 5, 32 a row, the first 28 of them): a ball is a hexagon, two pairs of triangles.
// frame(): 0 the half (+1 upper, -1 lower), 1 2 cos sin of the turn, 3 the eye's distance, 4 its height (negative), 5 6 cos sin of its look,
// 7 focal length, 8 9 the screen's middle, 10 11 the depth's factor and offset, 12 the half's first pair (an integer)
// Data (words): the wave along x (32), along z (+32)
KERNEL(waves_vs)() {
    int q = index(), col = q & 31, row = (uint)q >> 5;
    mem<0, int> wx(sdram(DATA_AT) + col * 2), wz(sdram(DATA_AT + 32) + row * 2);
    int wave = wx[0] + wz[0];
    float c = to_float(col), r_ = to_float(row);
    float gx = (c + c - 27.0f) * 150.0f, gz = (r_ + r_ - 25.0f) * 150.0f;
    float x = gx * frame(1) + gz * frame(2), z0 = gz * frame(1) - gx * frame(2);
    float y = to_float(wave) * INV(128) + frame(4), z = z0 + frame(3);                 // from the eye
    float up = y * frame(5) + z * frame(6), away = z * frame(5) - y * frame(6);      // as the eye sees them
    float w = rcp(away);
    float mx = x * frame(7) * w + frame(8), my = frame(9) - up * frame(7) * w, depth = w * frame(10) + frame(11);
    float r = (to_float(wave) * INV(512) + 90.0f) * frame(7) * w;                     // the ball's size
    float rs = r * frame(0);                                                         // -r for the lower half
    float tu = to_float(((12000 < wave) << 14) + 8192);                              // the crests take the other picture (u 96 instead of 32)
    float half = rs * INV(2), high = rs * (222.0f * INV(256));
    int x0 = to_int(mx + rs), x1 = to_int(mx + half), x2 = to_int(mx - half), x3 = to_int(mx - rs), y0 = to_int(my), y1 = to_int(my - high);
    float k = 7680.0f, slope = k * rcp(r), u0 = frame(0) * k + tu, v0 = 8192.0f;      // u, v at the first corner and 30 texels over r
    int pair = framei(12) + q;
    mem<0, float> rec(sdram(RREC) + pair * 64);
#define TRIANGLE(o)                                                                                                       \
    rec[o + 0] = depth; rec[o + 1] = 0.0f; rec[o + 2] = 0.0f; rec[o + 3] = u0; rec[o + 4] = slope; rec[o + 5] = 0.0f;   \
    rec[o + 6] = v0; rec[o + 7] = 0.0f; rec[o + 8] = slope;
    TRIANGLE(0) TRIANGLE(17)
    mem<0, int> ri = rec.as<int>();
    ri[13] = pack(x0, y0); ri[14] = pack(x1, y1); ri[15] = pack(x2, y1); ri[16] = pack(x3, y0);
    ri[12] = ((to_int(depth) - 2) & 0xFFFF) | (int)0xC0000000;                        // both triangles turn the same way
    float hx = mx + r, lx = mx - r, hy = my + r, ly = my - r;
    bool seen = (8.0f < hx) & (8.0f < hy) & (lx < (float)SCREEN_X) & (ly < (float)SCREEN_Y) & (20.0f < r) & (1024.0f < away) & (col < 28);    // on the screen, big enough, not at the eye
    int right = min(to_int(hx), 16368), left = max(to_int(lx), 0), bottom = min(to_int(hy), 16368), top = max(to_int(ly), 0);
#ifdef X138
    int lines = ((bottom - 8) & 0xFFF0) << 16 | top;
#else
    int lines = ((right - 8) & 0xFC00) << 10 | ((bottom - 8) & 0xFC00) << 16 | (top & 0xFC00) | (left & 0xFC00) >> 6;
#endif
    mem<0, int> yt(sdram(YTAB));
    yt[pair] = seen ? lines : (int)NOLINES;
}
