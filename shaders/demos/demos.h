// What the demos' shaders share: SDRAM places (words) as syn/host/mcu/demos/gpusetup.h has them, and the records' "no lines"
#pragma once
#include "tgpu.h"
enum { DATA_AT = 0x140000, XFORMED = 0x148000, RREC = 0x150000, YTAB = 0x172000, NOLINES = (int)0x80007FFF };

// the screen, in 1/16 pixel
#ifdef X138
enum { SCREEN_X = 320 * 16, SCREEN_Y = 240 * 16 };
#else
enum { SCREEN_X = 640 * 16, SCREEN_Y = 480 * 16 };
#endif

// a constant's reciprocal: exact; with -D HAND=1 as the hand-written programs made it, by the core's FRCP, whose last bits differ (to compare with them)
#ifdef HAND
#define INV(n) rcp(to_float(keep(n)))
#else
#define INV(n) (1.0f / (n))
#endif

// Four corners (XFORMED: 8 words a vertex: place packed, x, y, depth, u, v, a word of the demo's (mark), depth as an integer)
struct Corner {
    int xy, mark, zi; float x, y, z, u, v;
    INL Corner(int i, uint from = XFORMED) {
        mem<0, int> m(sdram(from) + i * 16);
        mem<0, float> f = m.as<float>();
        xy = m[0]; x = f[1]; y = f[2]; z = f[3]; u = f[4]; v = f[5]; mark = m[6]; zi = lo16(m[7]);
    }
};
// the record of quad q (two triangles: p0 p1 p2, p0 p2 p3) in recs and its word of the y table in ytab (SDRAM words of the launches' first pair);
// du is added to u; draw: 0 leaves it out; a triangle with a0 * a0 < tiny has no area; CULL: so has one seen from behind (area * facing < 0), but where both != 0
template <bool CULL = false>
INL void quad_record(int q, int recs, int ytab, const Corner &p0, const Corner &p1, const Corner &p2, const Corner &p3, float du, bool draw, float tiny = 65535.0f, float facing = 0.0f, int both = 0) {
    float x1 = p1.x - p0.x, x2 = p2.x - p0.x, x3 = p3.x - p0.x, y1 = p1.y - p0.y, y2 = p2.y - p0.y, y3 = p3.y - p0.y;
    float a0 = x1 * y2 - y1 * x2, a1 = x2 * y3 - y2 * x3;
    int none0 = a0 * a0 < tiny, none1 = a1 * a1 < tiny;
    int s0 = a0 < 0.0f, s1 = a1 < 0.0f;
    if (CULL) { none0 |= (a0 * facing < 0.0f) & !both; none1 |= (a1 * facing < 0.0f) & !both; }
    float i0 = rcp(a0), i1 = rcp(a1);
    int rec = sdram(recs) + q * 64;                           // 32 words a record
    mem<0, float> first(none0 ? rec + 34 : rec), second(none0 ? rec : rec + 34);
    float z1 = p1.z - p0.z, z2 = p2.z - p0.z, z3 = p3.z - p0.z, u1 = p1.u - p0.u, u2 = p2.u - p0.u, u3 = p3.u - p0.u, v1 = p1.v - p0.v, v2 = p2.v - p0.v, v3 = p3.v - p0.v;
    first[0] = p0.z; first[1] = (z1 * y2 - z2 * y1) * i0; first[2] = (z2 * x1 - z1 * x2) * i0;
    first[3] = p0.u + du; first[4] = (u1 * y2 - u2 * y1) * i0; first[5] = (u2 * x1 - u1 * x2) * i0;
    first[6] = p0.v; first[7] = (v1 * y2 - v2 * y1) * i0; first[8] = (v2 * x1 - v1 * x2) * i0;
    second[0] = p0.z; second[1] = (z2 * y3 - z3 * y2) * i1; second[2] = (z3 * x2 - z2 * x3) * i1;
    second[3] = p0.u + du; second[4] = (u2 * y3 - u3 * y2) * i1; second[5] = (u3 * x2 - u2 * x3) * i1;
    second[6] = p0.v; second[7] = (v2 * y3 - v3 * y2) * i1; second[8] = (v3 * x2 - v2 * x3) * i1;

    bool any = none0 | none1;
    mem<0, int> r(rec);
    r[13] = p0.xy; r[14] = none0 ? p2.xy : p1.xy; r[15] = none0 ? p3.xy : p2.xy; r[16] = any ? p0.xy : p3.xy;
    int near = min(min(min(min(32767, p0.zi), p1.zi), p2.zi), p3.zi);
    r[12] = ((near - 2) & 0xFFFF) | (none0 ? s1 : s0) << 31 | (s1 & !any) << 30;

    int lx = min(min(min(lo16(p0.xy), lo16(p1.xy)), lo16(p2.xy)), lo16(p3.xy)), hx = max(max(max(lo16(p0.xy), lo16(p1.xy)), lo16(p2.xy)), lo16(p3.xy));
    int ly = min(min(min(hi16(p0.xy), hi16(p1.xy)), hi16(p2.xy)), hi16(p3.xy)), hy = max(max(max(hi16(p0.xy), hi16(p1.xy)), hi16(p2.xy)), hi16(p3.xy));
    lx = max(lx, 0); ly = max(ly, 0); hx = min(hx, 16368); hy = min(hy, 16368);
    bool seen = (8 < hx) & (8 < hy) & (lx < SCREEN_X) & (ly < SCREEN_Y) & draw & !(none0 & none1);
#ifdef X138
    int lines = ((hy - 8) & 0xFFF0) << 16 | ly;
#else
    int lines = ((hx - 8) & 0xFC00) << 10 | ((hy - 8) & 0xFC00) << 16 | (ly & 0xFC00) | (lx & 0xFC00) >> 6;
#endif
    mem<0, int> yt(sdram(ytab));
    yt[q] = seen ? lines : (int)NOLINES;
}
