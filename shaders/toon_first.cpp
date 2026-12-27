// The toon demo's first programs, which were written by hand (tools/shc32/same/first_vs.s, first_setup.s), the same computation step by step
#include "tgpu.h"

// a vertex: turned, on the screen, its light, its place in the outline. frame(): 0 the eye's distance, 1 cos, 2 -sin, 3 sin, 4 5 middle and scale of x, 6 7 of y, 8 9 of the depth,
// 10 .. 12 the light, 13 14 the outline's width, 15 the launch's first vertex (an integer)
KERNEL(first_vs)() {
    int i = index();
    mem<2, float> r((i & 255) << 5);
    ring<int> out(((framei(15) + i) * 8 & 4095) + 0xC000);
    float px = r[0], py = r[1], pz = r[2], nx = r[3], ny = r[4], nz = r[5];
    float z = pz * frame(1) + frame(0); z = z + px * frame(2);
    float x = pz * frame(3); x = x + px * frame(1);
    float w = rcp(z), xw = x * w, yw = py * w;
    float sx = xw * frame(5) + frame(4), sy = yw * frame(7) + frame(6);
    out[0] = pack(to_int(sx), to_int(sy));
    out.as<float>()[2] = nx * frame(10) + ny * frame(11) + nz * frame(12);
    float qz = nz * frame(1) + nx * frame(2), qx = nz * frame(3) + nx * frame(1);
    float away = qz + qx * xw + ny * yw;
    out[1] = pack(to_int(w * frame(9) + frame(8)), away < r[6]);
    out[3] = pack(to_int(qx * frame(13) + sx), to_int(ny * frame(14) + sy));
    r.as<int>().done(12, 0x20000);
}

// The setup: a thread takes a pair of triangles (v0 v1 v2, v0 v2 v3); those seen from the front, or drawn from both sides, go into the pair's record in the shared memory;
// those seen from behind are the outline, into the same record or, where that is taken, one of its own in the SDRAM. framei(): 0 the y table for the launch's first pair, 1 the records, 4 the y table;
// frame(2), frame(3): the ink's place in the texture
#define BIAS 48
#define NOLINES (int)0x80007FFF
struct Corners {
    vec3 x, y; float a0, a1;                         // from the first corner to the others; twice the areas
    INL Corners(int p0, int p1, int p2, int p3) {
        float x0 = to_float(p0), y0 = to_float(p0 >> 16);
        x = vec3{to_float(p1), to_float(p2), to_float(p3)} - vec3{x0, x0, x0};
        y = vec3{to_float(p1 >> 16), to_float(p2 >> 16), to_float(p3 >> 16)} - vec3{y0, y0, y0};
        a0 = x.x * y.y - y.x * x.y; a1 = x.y * y.z - y.y * x.z;
    }
};
INL int min4(int a, int b, int c, int d) { return min(min(min(a, b), c), d); }
INL int max4(int a, int b, int c, int d) { return max(max(max(a, b), c), d); }
struct Box {
    int word; bool empty;                            // the y table's word without the depth's class; no pixel's middle is in the box
    INL Box(int a, int b, int c, int d) {
        int lx = min4(lo16(a), lo16(b), lo16(c), lo16(d)), ly = min4(hi16(a), hi16(b), hi16(c), hi16(d));
        int hx = max4(lo16(a), lo16(b), lo16(c), lo16(d)) - 8, hy = max4(hi16(a), hi16(b), hi16(c), hi16(d)) - 8;
        empty = ((hx & 0xFFF0) < (lx + 7 & 0xFFF0)) | ((hy & 0xFFF0) < (ly + 7 & 0xFFF0));
        word = (ly & 0xFC00) | (lx & 0xFC00) >> 6 | (hx & 0xFC00) << 10 | (hy & 0xFC00) << 16;
    }
};
struct Edges {
    float r0, r1, a0, b0, c0, d0, a1, b1, c1, d1;
    INL Edges(const Corners& k) {
        r0 = rcp(k.a0); r1 = rcp(k.a1);
        a0 = k.y.y * r0; b0 = k.y.x * r0; c0 = k.x.x * r0; d0 = k.x.y * r0;
        a1 = k.y.z * r1; b1 = k.y.y * r1; c1 = k.x.y * r1; d1 = k.x.z * r1;
    }
};
INL int second(int k) { return k == 11 ? 29 : 17 + k; }     // where the second triangle's number k is in a record
// v: from the first corner to the others -> numbers n + 1, n + 2 of both triangles
template <class R> INL void plane(R r, int n, const Edges& e, vec3 v) {
    r[n + 1] = v.x * e.a0 - v.y * e.b0; r[n + 2] = v.y * e.c0 - v.x * e.d0;
    r[second(n + 1)] = v.y * e.a1 - v.z * e.b1; r[second(n + 2)] = v.z * e.c1 - v.y * e.d1;
}
template <class R> INL int finish(R r, int neg0, int neg1, int word, int z) {
    r.done(28, 1 << 16); r.done(12, (z - 2 & 0xFFFF) | neg0 << 31 | (neg1 & 1) << 30 | 1 << 16);
    return word | ((z ^ 0x8000) << 4 & 0xF0000);
}
KERNEL(first_setup)() {
    int q = index(); mem<2, int> rec((q & 127) << 6); auto recf = rec.as<float>();
    int i01 = rec[0], i23 = rec[1];
    ring<int> v0(i01 & 0xFFFF), v1((uint)i01 >> 16), v2(i23 & 0xFFFF), v3((uint)i23 >> 16);
    int p0 = v0[0], p1 = v1[0], p2 = v2[0], p3 = v3[0], fl = rec[18], two = rec[19];
    int wy = NOLINES, oy = NOLINES; bool used = false;
    Corners k(p0, p1, p2, p3);
    int b0 = k.a0 < 0, b1 = k.a1 < 0, n0 = b0 & fl, n1 = b1 & fl; bool f0 = (0 < k.a0) | n0, f1 = (0 < k.a1) | n1;
    b0 &= fl >> 1; b1 &= fl >> 1;
    if (f0 | f1) {
        int c1 = f0 ? p1 : p0, c3 = f1 ? p3 : p0; Box b(p0, c1, p2, c3);
        if (!b.empty) {
            used = true;
            int z0 = v0[1], z1 = v1[1], z2 = v2[1], z3 = v3[1];
            vec3 du = {recf[2], recf[5], recf[16]}, dv = {recf[4], recf[7], recf[17]};
            float l0 = v0.as<float>()[2], d0 = to_float(z0);
            vec3 dl = vec3{v1.as<float>()[2], v2.as<float>()[2], v3.as<float>()[2]} - vec3{l0, l0, l0}, dz = vec3{to_float(z1), to_float(z2), to_float(z3)} - vec3{d0, d0, d0};
            Edges e(k);
            recf[0] = d0; recf[17] = d0; plane(recf, 0, e, dz); plane(recf, 3, e, du); plane(recf, 6, e, dv); recf[9] = l0; recf[26] = l0; plane(recf, 9, e, dl);
            rec[13] = p0; rec[14] = c1; rec[15] = p2; rec[16] = c3;
            wy = finish(rec, n0, n1, b.word, min4(lo16(z0), lo16(z1), lo16(z2), lo16(z3)));
        }
    }
    if (b0 | b1) {
        int z0 = v0[1], z1 = v1[1], z2 = v2[1], z3 = v3[1];
        if ((uint)(z0 | z1 | z2 | z3) >> 16 & (!used | (two != 0))) {
            int p0 = v0[3], p1 = v1[3], p2 = v2[3], p3 = v3[3], c1 = b0 ? p1 : p0, c3 = b1 ? p3 : p0; Corners k(p0, p1, p2, p3); Box b(p0, c1, p2, c3);
            if (!b.empty) {
                mem<0, int> to(used ? two * 64 + framei(1) : rec.a); auto f = to.as<float>();
                float d0 = to_float(z0 + BIAS); vec3 dz = vec3{to_float(z1 + BIAS), to_float(z2 + BIAS), to_float(z3 + BIAS)} - vec3{d0, d0, d0};
                Edges e(k); f[0] = d0; f[17] = d0; plane(f, 0, e, dz);
                UNROLL for (int t = 0; t < 2; t++) {
                    int o = t ? 17 : 0;
                    f[o + 3] = frame(2); f[o + 4] = 0; f[o + 5] = 0; f[o + 6] = frame(3); f[o + 7] = 0; f[o + 8] = 0; f[o + 9] = 1; f[o + 10] = 0; f[t ? 29 : 11] = 0;
                }
                to[13] = p0; to[14] = c1; to[15] = p2; to[16] = c3;
                int w = finish(to, (k.a0 < 0) & b0, (k.a1 < 0) & b1, b.word, min4(lo16(z0 + BIAS), lo16(z1 + BIAS), lo16(z2 + BIAS), lo16(z3 + BIAS)));
                if (used) oy = w; else wy = w;
                used = true;
            }
        }
    }
    if (!used) { rec.done(28, 1 << 17); rec.done(12, 1 << 17); }
    mem<0, int>(framei(0) + q * 2)[0] = wy;
    if (two) mem<0, int>(framei(4) + two * 2)[0] = oy;
}
