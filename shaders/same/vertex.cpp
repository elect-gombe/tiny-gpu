// The same computation as the hand-written programs, step by step: what tools/shc/wide/compare.py measures the compiler with
// The vertex programs of syn/host/run_vtx.py, for tools/shc
#include "tgpu.h"
#ifndef STRIDE
#define STRIDE 4
#endif

struct vec4 { float x, y, z, w; };

// A vertex's slot in the shared memory (region 2): position, matrix address (word 6), normal (word 8 ..); word 25 = 2 gives it back.
// Header (region 1): 0 iterations, 4 output address, 5 vertices a block (4 a turn), 6 .. 11 offsets, 12 output words a turn
INL vec4 column(mem<0, float> m, int c) { m = m + 4 * c; return {m[0], m[1], m[2], m[3]}; }

#ifdef LA
INL int light_of(vec3 n) { return to_int(n.x * bits(LA) + n.y * bits(LB) + n.z * bits(LC)); }
#endif

template <int ROWS, class Out> INL void vertices(Out out) {
    mem<1, int> h(0);
    int n = h[0], step = h[5], next = h[12];
    int j = block_id() * step + thread_id();
    mem<0, int> o(h[4] + j * STRIDE);
    mem<1, float> f(6);
    vec3 off = {f[0], f[1], f[2]};
    do {
        mem<2, int> r((j & 255) << 5);
        mem<2, float> p = r.as<float>();
        float x = p[0], y = p[1], z = p[2];
        mem<0, float> m(r[6]);
        vec3 nr = {};
        if (ROWS > 0) nr = {p[4], p[5], p[6]};
        r[25] = 2;
        vec4 a = column(m, 0);
        vec4 s = {a.x * x, a.y * x, a.z * x, a.w * x};
        vec4 b = column(m, 1);
        s = {s.x + b.x * y, s.y + b.y * y, s.z + b.z * y, s.w + b.w * y};
        vec4 c = column(m, 2);
        s = {s.x + c.x * z, s.y + c.y * z, s.z + c.z * z, s.w + c.w * z};
        vec4 d = column(m, 3);
        s = {s.x + d.x, s.y + d.y, s.z + d.z, s.w + d.w};
        vec3 k = {};                              // the normal through rows 0, 1 and 3
        if (ROWS > 0) k = vec3{a.x, a.y, a.w} * nr.x + vec3{b.x, b.y, b.w} * nr.y + vec3{c.x, c.y, c.w} * nr.z;
        out(o, s, k, off);
        j += 4;
        o = o + next;
    } while (--n != 0);
}

INL void project(mem<0, int> o, vec4 s, vec3 off) {
    float w = rcp(s.w);
    vec3 q = vec3{s.x, s.y, s.z} * w + off;
    o[0] = to_int(q.x); o[1] = to_int(q.y); o[2] = to_int(q.z);
}

KERNEL(plain)() {
    vertices<0>([](mem<0, int> o, vec4 s, vec3, vec3 off) IN_LINE { project(o, s, off); });
}

#ifdef LA
KERNEL(lit)() {
    vertices<3>([](mem<0, int> o, vec4 s, vec3 n, vec3 off) IN_LINE {
        project(o, s, off);
        o[3] = light_of(n);
    });
}
#endif

// rows of 4 numbers from region 0, times x, y, w and 1. Read them before the first store into region 0: accesses of a region keep their order at a store
struct row { float x, y, w, one; };
INL row row_at(int at) { mem<0, float> g(at); return {g[0], g[1], g[2], g[3]}; }
INL float operator*(row r, vec4 s) { return s.x * r.x + s.y * r.y + s.w * r.w + r.one; }

#ifdef WX
// one program for a vertex, how far its outline moves (word 4) and its shadow on the floor (words 5 .. 7)
KERNEL(all)() {
    vertices<3>([](mem<0, int> o, vec4 s, vec3 n, vec3 off) IN_LINE {
        row X = row_at(0), Y = row_at(8), W = row_at(16);
        mem<0, float> g(24);
        float depth0 = g[0], depth1 = g[1];
        int dx = to_int(n.x * bits(WX)), dy = to_int(n.y * bits(WY));
        o[4] = dx + (dy << 8) + 0x8080;
        o[3] = light_of(n);
        float w = rcp(W * s);
        o[5] = to_int(X * s * w + off.x);
        o[6] = to_int(Y * s * w + off.y);
        o[7] = to_int(depth1 * w + depth0);
        project(o, s, off);
    });
}
#endif

#ifdef VIEW
// x, y, depth from the light, without perspective
KERNEL(light)() {
    vertices<0>([](mem<0, int> o, vec4 s, vec3, vec3) IN_LINE {
        row X = row_at(VIEW), Y = row_at(VIEW + 8), Z = row_at(VIEW + 16);
        o[0] = to_int(X * s); o[1] = to_int(Y * s); o[2] = to_int(Z * s);
        o[3] = 0;
    });
}
#endif

// out = a wa + b wb for pairs of matrices. Slot: 0, 1, 2 the addresses of a, b, out; 4, 6 the weights
KERNEL(mix)() {
    mem<1, int> h(0);
    int n = h[0], step = h[5];
    int j = block_id() * step + thread_id();
    do {
        mem<2, int> r((j & 255) << 5);
        mem<0, float> a(r[0]), b(r[1]), o(r[2]);
        float wa = r.as<float>()[2], wb = r.as<float>()[3];
        r[25] = 2;
        UNROLL for (int c = 0; c < 16; c += 8) {         // a cache line of each at a time
            float x[8], y[8];
            for (int i = 0; i < 8; i++) x[i] = a[c + i];
            for (int i = 0; i < 8; i++) y[i] = b[c + i];
            for (int i = 0; i < 8; i++) o[c + i] = x[i] * wa + y[i] * wb;
        }
        j += 4;
    } while (--n != 0);
}

#ifdef COPY_W
// W x H pixels of a frame (region 0, 512 a line) to the texture (region 1: tiles of 8 x 8) from (4 TU, 4 TV) on: a block 4 lines
KERNEL(copy)() {
    constexpr int N = COPY_W / 4;
    int y = block_id(), i = thread_id(), n = (N + 3) / 4;
    mem<0, int> line(y * 2048);
    int tv = y + COPY_TV, to = (tv >> 1) * 2048 + (tv & 1) * 32;
    NO_UNROLL do {
        int x = min(i, N - 1), tu = x + COPY_TU;
        mem<0, int> s = line + 4 * x;
        mem<1, int> d(to + (int)((uint)tu >> 1) * 64 + (tu & 1) * 4);
        UNROLL for (int k = 0; k < 4; k++) {     // (regions 0 and 1 are one cache: 4 loads together, then 4 stores)
            int c[4];
            for (int l = 0; l < 4; l++) c[l] = s[512 * k + l];
            for (int l = 0; l < 4; l++) d[8 * k + l] = c[l];
        }
        i += 4;
    } while (--n != 0);
}
#endif
