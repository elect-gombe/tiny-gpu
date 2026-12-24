// The vertex programs of syn/host/run_vtx.py, for tools/shc
#include "tgpu.h"
#ifndef STRIDE
#define STRIDE 4
#endif
#define TURN 16                                  // entries from a thread's turn to its next one: 4 blocks share a launch (syn/host/run_frame.py LONG)

struct vec4 { float x, y, z, w; };

// A vertex's slot in the shared memory (region 2): position, matrix address (word 6), normal (word 8 ..); word 25 = 2 gives it back.
// Header (region 1): 0 turns, 4 output address, 5 vertices from a block to the next, 6 .. 11 offsets, 12 output words a turn
INL vec4 column(mem<0, float> m, int c) { m = m + 4 * c; return {m[0], m[1], m[2], m[3]}; }

#ifdef LA
INL int light_of(vec3 n) { return to_int(n.x * bits(LA) - THR + n.y * bits(LB) + n.z * bits(LC)); }      // THR: the light below which it is in the shade
#endif

template <int ROWS, class Out> INL void vertices(Out out) {
    mem<1, int> h(0);
    int n = h[0], step = h[5], next = h[12];
    int j = block_id() * step + thread_id(), end = j + n * TURN;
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
        j += TURN;
        o = o + next;
    } while (all_differ(j, end));
}

INL void project(mem<0, int> o, vec4 s, vec3 off) {
    float w = rcp(s.w);
    vec3 q = vec3{s.x, s.y, s.z} * w + off;
#ifdef FRAME
    q.z = w * frame(13) + frame(12);          // the matrices' third row is a multiple of the last one and a number: nobody reads it
#endif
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

// rows of 4 numbers, for 1, x, y and w: the frame's constants from 4 r on (FRAME), or from region 0, word at + 8 r, as x, y, w, 1.
// (Read them before the first store into region 0: accesses of a region keep their order at a store)
struct row { float one, x, y, w; };
#ifdef FRAME
INL row row_at(int, int r) { return {frame(4 * r), frame(4 * r + 1), frame(4 * r + 2), frame(4 * r + 3)}; }
#else
INL row row_at(int at, int r) { mem<0, float> g(at + 8 * r); return {g[3], g[0], g[1], g[2]}; }
#endif
INL float operator*(row r, vec4 s) { return r.one + s.x * r.x + s.y * r.y + s.w * r.w; }

#ifdef WX
// one program for a vertex, how far its outline moves (word 4) and its shadow on the floor (words 5 .. 7)
KERNEL(all)() {
    vertices<3>([](mem<0, int> o, vec4 s, vec3 n, vec3 off) IN_LINE {
        row X = row_at(0, 0), Y = row_at(0, 1), W = row_at(0, 2);
#ifdef FRAME
        float depth0 = frame(12), depth1 = frame(13);
#else
        mem<0, float> g(24);
        float depth0 = g[0], depth1 = g[1];
#endif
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
// x, y, depth from the light, without perspective (word 3 stays as it is: the setup program of a flat triangle does not read it)
KERNEL(light)() {
    vertices<0>([](mem<0, int> o, vec4 s, vec3, vec3) IN_LINE {
        row X = row_at(VIEW, 0), Y = row_at(VIEW, 1), Z = row_at(VIEW, 2);
        o[0] = to_int(X * s); o[1] = to_int(Y * s); o[2] = to_int(Z * s);
    });
}
#endif

#ifdef FRAME
#define ROW(i) (((i) & 3) != 2)
#else
#define ROW(i) 1
#endif
// OUT = 3: the results go to region 3's upper half, which is region 0 again, but a line written there is not read first (dmem_sd.sv)
#ifndef OUT
#define OUT 0
#endif
// out = a wa + b wb for pairs of matrices. Slot: 0, 1, 2 the addresses of a, b, out; 4, 6 the weights
KERNEL(mix)() {
    mem<1, int> h(0);
    int n = h[0], step = h[5];
    int j = block_id() * step + thread_id(), end = j + n * TURN;
    do {
        mem<2, int> r((j & 255) << 5);
        mem<0, float> a(r[0]), b(r[1]);
        mem<OUT, float> o(r[2]);
        float wa = r.as<float>()[2], wb = r.as<float>()[3];
        r[25] = 2;
        UNROLL for (int c = 0; c < 16; c += 8) {         // a cache line of each at a time
            float x[8], y[8];
            for (int i = 0; i < 8; i++) if (ROW(i)) x[i] = a[c + i];
            for (int i = 0; i < 8; i++) if (ROW(i)) y[i] = b[c + i];
            for (int i = 0; i < 8; i++) if (ROW(i)) o[c + i] = x[i] * wa + y[i] * wb;
        }
        j += TURN;
    } while (all_differ(j, end));
}

#ifdef COPY_W
// W x H pixels of a frame (region 0 from COPY_S on, 512 a line) to the texture (tiles of 8 x 8) from (4 TU, 4 TV) on. A block has 16 columns, so that the blocks at
// work use different cache lines. Two lines at a time: they fill a cache line of each tile, and region 3's upper half does not read it first (dmem_sd.sv; the host
// picks COPY_S so that no line of the frame takes its place before). Region 1 does: for a last block with half a tile
template <int R> INL void strip() {
    int x = min(block_id() * 4 + thread_id(), COPY_W / 4 - 1), tu = x + COPY_TU;
    mem<0, int> s(COPY_S + 4 * x);
    mem<R, int> d((int)((COPY_TV >> 1) * 2048u) + (COPY_TV & 1) * 32 + (int)((uint)tu >> 1) * 64 + (tu & 1) * 4);
    int n = COPY_H / 4, step = COPY_TV & 1 ? 2016 : 32;
    NO_UNROLL do {
        UNROLL for (int k = 0; k < 4; k += 2) {
            int c[8];
            UNROLL for (int l = 0; l < 8; l++) c[l] = s[512 * (k + (l >> 2)) + (l & 3)];
            UNROLL for (int l = 0; l < 8; l++) d[8 * (k + (l >> 2)) + (l & 3)] = c[l];
        }
        s = s + 2048;
        d = d + step; step = 2048 - step;
    } while (--n != 0);
}
KERNEL(copy)() {
    if (COPY_W % 8 != 0 && block_id() == COPY_W / 16) { strip<1>(); return; }
    strip<3>();
}
#endif
