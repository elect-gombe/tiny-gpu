// The same computation as the hand-written programs, step by step: what tools/shc/wide/compare.py measures the compiler with
// The setup program for pairs of triangles (v0, v1, v2), (v0, v2, v3): syn/host/run_setup.py kernel_p, for tools/shc
#include "tgpu.h"
// PART: 0 the triangles as they are, 1 the outline, 2 the shadow on the floor. CULL: 0 or 1: triangles whose area has this sign are not drawn; -1: all are.
// FLAT: one texel and no light: only the depth has a plane. HR, HB: the header's region and address. LIT: a fourth plane, the light

struct point { int x, y, z; };

INL point fetch(mem<0, int> v) {
    if (PART == 2) return {v[5], v[6], v[7]};
    point p = {v[0], v[1], v[2]};
    if (PART == 1) {
        int m = v[4];
        p.x += (m & 255) - 128;
        p.y += ((uint)m >> 8) - 128;
    }
    return p;
}

struct slopes { float p1, p2, p3, p4; };         // of a plane from the differences at two corners

INL void plane(mem<2, float> r, int first, int at, int last, float a0, float d1, float d2, slopes s) {
    r[first] = a0;
    r[at] = d1 * s.p1 - d2 * s.p2;
    r[last] = d2 * s.p3 - d1 * s.p4;
}

KERNEL(pairs)() {
    mem<HR, int> h(HB);
    int n = h[0], per = h[2], step = h[3], zc0 = h[4], zc1 = h[5];
    int j = block_id() * per + thread_id() + YBIT;
    do {
        mem<2, int> s((j & 127) << 6);
        mem<2, float> f = s.as<float>();
        mem<0, int> v0(s[12]), v1(s[13]), v2(s[14]), v3(s[15]);
        float u0 = f[0], v_0 = f[3];
        float u1 = 0, u2 = 0, u3 = 0, t1 = 0, t2 = 0, t3 = 0, l0 = 0, l1 = 0, l2 = 0, l3 = 0;
        if (!FLAT) {
            u1 = f[1]; u2 = f[2]; t1 = f[4]; t2 = f[5]; u3 = f[16]; t3 = f[17];
            if (LIT) {
                l0 = to_float(v0[3]);
                l1 = to_float(v1[3]) - l0; l2 = to_float(v2[3]) - l0; l3 = to_float(v3[3]) - l0;
            }
        }
        point a = fetch(v0), b = fetch(v1), c = fetch(v2), d = fetch(v3);

        float dx1 = to_float(b.x - a.x), dy1 = to_float(b.y - a.y);
        float dx2 = to_float(c.x - a.x), dy2 = to_float(c.y - a.y);
        float dx3 = to_float(d.x - a.x), dy3 = to_float(d.y - a.y);
        float area1 = dx1 * dy2 - dy1 * dx2, area2 = dx2 * dy3 - dy2 * dx3;
        int sign1 = hi(area1), sign2 = hi(area2);
        float r1 = rcp(area1), r2 = rcp(area2);
        slopes s1 = {dy2 * r1, dy1 * r1, dx1 * r1, dx2 * r1}, s2 = {dy3 * r2, dy2 * r2, dx2 * r2, dx3 * r2};

        // the y table: the lines and a depth class
        mem<3, int> yt(j << 1);
        yt[0] = min(min(min(a.y, b.y), c.y), d.y);
        int low = max(max(max(a.y, b.y), c.y), d.y) - 8 & 0xFFF0;
        int z = min(min(min(a.z, b.z), c.z), d.z);
        if (PART == 1) z += AWAY;
        low |= (uint)((z - zc0) << zc1) >> 12;
        if (CULL >= 0) {
            int m1 = CULL ? (int)((uint)sign1 >> 15) - 1 : -(int)((uint)sign1 >> 15);
            int m2 = CULL ? (int)((uint)sign2 >> 15) - 1 : -(int)((uint)sign2 >> 15);
            low &= m1 | m2;
            b.x = (b.x - a.x & m1) + a.x; b.y = (b.y - a.y & m1) + a.y;
            d.x = (d.x - a.x & m2) + a.x; d.y = (d.y - a.y & m2) + a.y;
        }
        yt[1] = low;

        float z0 = to_float(a.z), z1 = to_float(b.z) - z0, z2 = to_float(c.z) - z0, z3 = to_float(d.z) - z0;
        if (PART == 1) z0 = z0 + to_float(AWAY);
        constexpr int T = LIT ? 17 : 14;         // the second triangle's constants
        plane(f, 0, 1, 2, z0, z1, z2, s1);
        plane(f, T, T + 1, T + 2, z0, z2, z3, s2);
        if (FLAT) {
            for (int k = 1; k < 3 + LIT; k++) {
                f[3 * k] = f[T + 3 * k] = k == 1 ? u0 : k == 2 ? v_0 : 0;
                f[3 * k + 1] = f[3 * k + 2] = f[T + 3 * k + 1] = f[k == 3 ? 29 : T + 3 * k + 2] = 0;
            }
        } else {
            plane(f, 3, 4, 5, u0, u1, u2, s1); plane(f, T + 3, T + 4, T + 5, u0, u2, u3, s2);
            plane(f, 6, 7, 8, v_0, t1, t2, s1); plane(f, T + 6, T + 7, T + 8, v_0, t2, t3, s2);
            if (LIT) { plane(f, 9, 10, 11, l0, l1, l2, s1); plane(f, 26, 27, 29, l0, l2, l3, s2); }
        }
        mem<2, int> q = s + (LIT ? 26 : 18);
        q[0] = a.x; q[1] = a.y; q[2] = b.x; q[3] = b.y; q[4] = c.x; q[5] = c.y;
        s[LIT ? 32 : 26] = d.x; s[LIT ? 33 : 27] = d.y;
        s[24] = z;
        s[57] = 1;                               // the slot's two halves are done
        s[25] = (sign1 & 0x8000) | (uint)(sign2 & 0x8000) >> 1 | 1;
        j += step;
    } while (--n != 0);
}
