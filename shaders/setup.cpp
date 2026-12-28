// The setup program for pairs of triangles (v0, v1, v2), (v0, v2, v3): syn/host/run_setup.py kernel_p, for tools/shc
#include "tgpu.h"
// PART: 0 the triangles as they are, 1 the outline, 2 the shadow on the floor. CULL: 0 or 1: triangles whose area has this sign are not drawn; -1: all are.
// FLAT: one texel, always in the shade: only the depth has a plane. HR, HB: the header's region and address. LIT: a fourth plane, the light (below 0: in the shade)
// The list's entry (tools/shc/wide/port.py pair_entry) is laid out as the record, whose place in the shared memory it comes to: u0 and v0 are where they stay, a flat
// triangle's zeros too; the vertices' addresses and the differences are in words that get their own numbers later.
// MARK: a triangle with its three vertices in the shade gets -32768 as the light plane's first number, so that the pixel shader can tell (its slopes stay)
// SKIP: a group of 4 pairs with nothing to draw (turned away, off the screen, no pixel's centre in the box) leaves the rest out. It is a branch, so sim/order_loop.py does not
// search an order for this loop; the outline is faster without (port.py)
#ifndef SKIP
#define SKIP 0
#endif
#ifndef MARK
#define MARK 0
#endif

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

INL void plane(mem<2, float> r, int at, int last, float d1, float d2, slopes s) {
    r[at] = d1 * s.p1 - d2 * s.p2;
    r[last] = d2 * s.p3 - d1 * s.p4;
}

KERNEL(pairs)() {
    mem<HR, int> h(HB);
    int n = h[0], per = h[2], step = h[3], zc0 = h[4], zc1 = h[5];
    int j = block_id() * per + thread_id() + YBIT, end = j + n * step;      // (the numbers a thread takes are all different)
    do {
        mem<2, int> s((j & 127) << 6);
        mem<2, float> f = s.as<float>();
        mem<0, int> v0(s[0]), v1(s[1]), v2(s[2]), v3(s[3]);
        point a = fetch(v0), b = fetch(v1), c = fetch(v2), d = fetch(v3);

        float dx1 = to_float(b.x - a.x), dy1 = to_float(b.y - a.y);
        float dx2 = to_float(c.x - a.x), dy2 = to_float(c.y - a.y);
        float dx3 = to_float(d.x - a.x), dy3 = to_float(d.y - a.y);
        float area1 = dx1 * dy2 - dy1 * dx2, area2 = dx2 * dy3 - dy2 * dx3;
        int sign1 = hi(area1), sign2 = hi(area2);
        mem<3, int> yt(j << 1);
        int top = min(min(min(a.y, b.y), c.y), d.y), low = max(max(max(a.y, b.y), c.y), d.y) - 8 & 0xFFF0;
        int none = 0;                            // below 0: nothing of the pair is drawn: turned away, off the screen, or no pixel's centre in its box
        if (CULL >= 0 && SKIP) {
            int left = min(min(min(a.x, b.x), c.x), d.x), right = max(max(max(a.x, b.x), c.x), d.x) - 8 & 0xFFF0;
            none = (CULL ? sign1 & sign2 : ~(sign1 | sign2)) | low | right | (low + 8 - top) | (right + 8 - left) | (239 * 16 + 8 - top) | (319 * 16 + 8 - left);
        }
        if (CULL >= 0 && SKIP && all_negative(none)) {
            yt[0] = top; yt[1] = 0x8000;
            s[57] = 2; s[25] = 2;
        } else {
        float u1 = 0, u2 = 0, u3 = 0, t1 = 0, t2 = 0, t3 = 0, l1 = 0, l2 = 0, l3 = 0, first1 = MARK ? -32768 : -1, first2 = first1;
        if (!FLAT) {
            u1 = f[4]; u2 = f[5]; t1 = f[7]; t2 = f[2]; u3 = f[16]; t3 = f[18];
            if (LIT) {
                int i0 = v0[3], i1 = v1[3], i2 = v2[3], i3 = v3[3];
                float l0 = to_float(i0);
                l1 = to_float(i1) - l0; l2 = to_float(i2) - l0; l3 = to_float(i3) - l0;
                auto first = [&](int all) IN_LINE { return to_float(min(i0, (int)((uint)all >> 15) + 0x7FFF)); };
                first1 = MARK ? first(i0 & i2 & i1) : l0; first2 = MARK ? first(i0 & i2 & i3) : l0;
            }
        }
        float r1 = rcp(area1), r2 = rcp(area2);
        slopes s1 = {dy2 * r1, dy1 * r1, dx1 * r1, dx2 * r1}, s2 = {dy3 * r2, dy2 * r2, dx2 * r2, dx3 * r2};

        // the y table: the lines and a depth class. A pair with nothing to draw has none, and its record stays in the shared memory (word 25 = 2)
        int done = 1;
        yt[0] = top;
        int z = min(min(min(a.z, b.z), c.z), d.z);
        if (PART == 1) z += AWAY;
        low |= (uint)((z - zc0) << zc1) >> 12;
        if (CULL >= 0) {
            int m1 = CULL ? (int)((uint)sign1 >> 15) - 1 : -(int)((uint)sign1 >> 15);
            int m2 = CULL ? (int)((uint)sign2 >> 15) - 1 : -(int)((uint)sign2 >> 15);
            int m = m1 | m2;
            if (SKIP) m = (int)((uint)none >> 15) - 1;
            low &= m;
            if (SKIP) low |= none & 0x8000;
            done = (m & 1) | 2;
            b.x = (b.x - a.x & m1) + a.x; b.y = (b.y - a.y & m1) + a.y;
            d.x = (d.x - a.x & m2) + a.x; d.y = (d.y - a.y & m2) + a.y;
        }
        yt[1] = low;

        float z0 = to_float(a.z), z1 = to_float(b.z) - z0, z2 = to_float(c.z) - z0, z3 = to_float(d.z) - z0;
        if (PART == 1) z0 = z0 + to_float(AWAY);
        constexpr int T = LIT ? 17 : 14;         // the second triangle's constants
        f[0] = z0; f[T] = z0;
        plane(f, 1, 2, z1, z2, s1);
        plane(f, T + 1, T + 2, z2, z3, s2);
        if (LIT) { f[9] = first1; f[26] = first2; }
        if (FLAT) {
            f[8] = 0; f[T + 7] = 0; f[T + 8] = 0;
            if (LIT) { f[10] = 0; f[11] = 0; f[27] = 0; f[29] = 0; }
        } else {
            plane(f, 4, 5, u1, u2, s1); plane(f, T + 4, T + 5, u2, u3, s2);
            plane(f, 7, 8, t1, t2, s1); plane(f, T + 7, T + 8, t2, t3, s2);
            if (LIT) { plane(f, 10, 11, l1, l2, s1); plane(f, 27, 29, l2, l3, s2); }
        }
        mem<2, int> q = s + (LIT ? 26 : 18);
        q[0] = a.x; q[1] = a.y; q[2] = b.x; q[3] = b.y; q[4] = c.x; q[5] = c.y;
        s[LIT ? 32 : 26] = d.x; s[LIT ? 33 : 27] = d.y;
        s[24] = z;
        s[57] = done;                            // the slot's two halves are done
        s[25] = (sign1 & 0x8000) | (uint)(sign2 & 0x8000) >> 1 | done;
        }
        j += step;
    } while (all_differ(j, end));
}
