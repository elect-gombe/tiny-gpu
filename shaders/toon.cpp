// The programs of the toon demo (syn/host/mcu/demos/toon.c: toon_*.s there are made from this file). tools/shc/same/toon_*.s compute the same, written by hand (toon_setup, toon_light_setup: by tools/spv)
#include "tgpu.h"
#ifndef SREC
#define SREC 0        // -D SREC=1: the setup programs for the circuit with SREC = 1 (src/band_ctl.sv): records of 16 words (the outline, the map of depths), 24 (light, or dark, all over) or 32
#endif                // 2: 8 words in place of the 16, and a pair's input has 8 words, not 16
#ifndef R8
#define R8 (SREC >= 2)
#endif
#ifndef P8
#define P8 (SREC >= 2)
#endif

// a vertex: turned, on the screen, its light, its place in the outline. frame(): 0 the eye's distance, 1 cos, 2 -sin, 3 sin, 4 5 middle and scale of x, 6 7 of y, 8 9 of the depth,
// 10 .. 12 the light, 13 14 the outline's width, 15 the place of the launch's first vertex in the ring (an integer)
KERNEL(toon_vs)() {
    EXACT                                             // (neighbours have to agree about where a corner is)
    int i = index();
    mem<2, float> r(i * 32);                          // (the bits above its place in the shared memory do not count, nor do those above the ring's)
    ring<int> out(framei(15) + i * 8);
    float px = r[0], py = r[1], pz = r[2], nx = r[3], ny = r[4], nz = r[5];
    float z = pz * frame(1) + frame(0) + px * frame(2), x = pz * frame(3) + px * frame(1);
    float w = rcp(z), xw = x * w, yw = py * w, sx = xw * frame(5) + frame(4), sy = yw * frame(7) + frame(6);
    out[0] = pack(to_int(sx), to_int(sy));
    out.as<float>()[2] = nx * frame(10) + ny * frame(11) + nz * frame(12);
    float qz = nz * frame(1) + nx * frame(2), qx = nz * frame(3) + nx * frame(1);
    out[1] = pack(to_int(w * frame(9) + frame(8)), qz + qx * xw + ny * yw < r[6]);
    out[3] = pack(to_int(qx * frame(13) + sx), to_int(ny * frame(14) + sy));
    r.as<int>().done(12, 0x20000);
}

INL int plane(int k, float x, float y) { return to_int(tri(k) + x * tri(k + 1) + y * tri(k + 2)); }
PIXEL(toon_ps)(float x, float y) {
    int z = plane(0, x, y), u = plane(3, x, y), v = plane(6, x, y), light = plane(9, x, y);
    emit(shade(tex(u, v), light), z);
}

// A thread takes a pair of triangles (v0 v1 v2, v0 v2 v3); those seen from the front, or drawn from both sides, go into the pair's record in the shared memory;
// those seen from behind are the outline, into the same record or, where that is taken, one of its own in the SDRAM. framei(): 0 the y table for the launch's first pair, 1 the records, 4 the y table;
// frame(2), frame(3): the ink's place in the texture. rec[18]: bit 0: drawn from one side only, 1: has an outline, 2: has a second record; rec[19]: that one's number
enum { EMPTY = (int)0x80007FFF, FINISHED = 0x10000, FREE = 0x20000, BIAS = 48, MAP = 0x178000 };      // (MAP: SHADOW, the map's place in the SDRAM)
struct Four { int a, b, c, d; };
INL Four vtx(int i01, int i23, int n) { return {ring<int>(i01 & 0xFFFF)[n], ring<int>((uint)i01 >> 16)[n], ring<int>(i23 & 0xFFFF)[n], ring<int>((uint)i23 >> 16)[n]}; }
struct Corners {
    vec3 x, y; float a0, a1;                         // from the first corner to the others; twice the areas
    INL Corners(Four p) {
        EXACT                                        // (which side is seen)
        float x0 = to_float(p.a), y0 = to_float(p.a >> 16);
        x = {to_float(p.b) - x0, to_float(p.c) - x0, to_float(p.d) - x0}; y = {to_float(p.b >> 16) - y0, to_float(p.c >> 16) - y0, to_float(p.d >> 16) - y0};
        a0 = x.x * y.y - y.x * x.y; a1 = x.y * y.z - y.y * x.z;
    }
};
INL int least(Four v) { return min(min(lo16(v.a), lo16(v.b)), min(lo16(v.c), lo16(v.d))); }
INL int most(Four v) { return max(max(lo16(v.a), lo16(v.b)), max(lo16(v.c), lo16(v.d))); }
struct Box {
    int word, empty;                                 // the y table's word without the depth's class; no pixel's middle is in the box
    INL Box(Four p) {
        Four y = {p.a >> 16, p.b >> 16, p.c >> 16, p.d >> 16}; int x0 = least(p), x1 = most(p) - 8, y0 = least(y), y1 = most(y) - 8;
        empty = keep(((x1 & 0xFFF0) < (x0 + 7 & 0xFFF0)) | ((y1 & 0xFFF0) < (y0 + 7 & 0xFFF0)));
        word = (x0 & 0xFC00) >> 6 | (y0 & 0xFC00) | (x1 & 0xFC00) << 10 | (y1 & 0xFC00) << 16;
    }
};
struct Edges { float a, b, c, d; };
INL Edges edges(float area, float xp, float yp, float xq, float yq) { float r = rcp(area); return {yq * r, yp * r, xp * r, xq * r}; }
INL int second(int k) { return k == 11 ? 29 : 17 + k; }     // where the second triangle's number k is in a record
// v: from the first corner to the others -> numbers n + 1, n + 2 of both triangles
template <class R> INL void slopes(R r, int n, Edges e, Edges f, vec3 v) {
    r[n + 1] = v.x * e.a - v.y * e.b; r[n + 2] = v.y * e.c - v.x * e.d; r[second(n + 1)] = v.y * f.a - v.z * f.b; r[second(n + 2)] = v.z * f.c - v.y * f.d;
}
template <class R> INL void corners(R r, Four k) { r[13] = k.a; r[14] = k.b; r[15] = k.c; r[16] = k.d; }
#if R8
// a record of 8 words, 8 .. 15: the depth only, the slopes as the upper halves of the numbers' bits
INL int upper(float a, float b) { return (bits_of(a) & 0xFFFF0000) | (int)((uint)bits_of(b) >> 16); }
template <class R> INL void shorts(R r, float z, Edges e, Edges f, vec3 v) { r[8] = z; auto i = r.template as<int>(); i[9] = upper(v.x * e.a - v.y * e.b, v.y * e.c - v.x * e.d); i[10] = upper(v.y * f.a - v.z * f.b, v.z * f.c - v.y * f.d); }
template <class R> INL void short_corners(R r, Four k) { r[11] = k.a; r[14] = k.b; r[15] = k.c; r[13] = k.d; }
#else
// a record of 16 words: the depth only
template <class R> INL void shorts(R r, float z, Edges e, Edges f, vec3 v) { r[0] = z; r[9] = z; r[1] = v.x * e.a - v.y * e.b; r[2] = v.y * e.c - v.x * e.d; r[10] = v.y * f.a - v.z * f.b; r[11] = v.z * f.c - v.y * f.d; }
template <class R> INL void short_corners(R r, Four k) { r[3] = k.a; r[14] = k.b; r[15] = k.c; r[13] = k.d; }
#endif
INL int depth(int word, int z) { return word | ((z ^ 0x8000) << 4 & 0xF0000); }
INL int last(int z, const Corners& c) { return (z - 2 & 0xFFFF) | FINISHED | (bits_of(c.a0) & 0x80000000) | (bits_of(c.a1) >> 1 & 0x40000000); }
KERNEL(toon_setup)() {
    int q = index(); mem<2, int> rec(q * 64); auto recf = rec.as<float>();
    int i01 = rec[0], i23 = rec[1]; Four p = vtx(i01, i23, 0); int fl = rec[P8 ? 7 : 18]; Corners c(p);
    int n0 = keep((c.a0 <= 0) & fl), n1 = keep((c.a1 <= 0) & fl), wy = keep(EMPTY), m = keep(FREE), two = P8 ? fl >> 3 : rec[19], oy = EMPTY;
    if (!(n0 & n1 & 1)) {
        Four k = {p.a, n0 & 1 ? p.a : p.b, p.c, n1 & 1 ? p.a : p.d}; Box b(k);
        if (!(b.empty & 1)) {
            Four z = vtx(i01, i23, 1), l = vtx(i01, i23, 2);
#if P8
            int d1 = rec[2], d2 = rec[4], d3 = rec[5]; recf[20] = recf[3]; recf[23] = recf[6];                       // (halves: u, v)
            vec3 du = {to_float(d1), to_float(d2), to_float(d3)}, dv = {to_float(d1 >> 16), to_float(d2 >> 16), to_float(d3 >> 16)};
#else
            vec3 du = {recf[2], recf[5], recf[16]}, dv = {recf[4], recf[7], recf[17]};
#endif
            float d0 = to_float(z.a), l0 = bits(l.a);
            Edges e = edges(c.a0, c.x.x, c.y.x, c.x.y, c.y.y), f = edges(c.a1, c.x.y, c.y.y, c.x.z, c.y.z);
            recf[0] = d0; recf[17] = d0; slopes(recf, 0, e, f, {to_float(z.b) - d0, to_float(z.c) - d0, to_float(z.d) - d0});
#if SREC
            slopes(recf, 3, e, f, du);
            int any = l.a | l.b | l.c | l.d, none = keep((any & 0x7FFFFFFF) == 0 | any >= 0), all = keep((l.a & l.b & l.c & l.d) < 0) & ~none, same = none | all, kind = (none & 1) + (all & 1) * 2;      // light, or dark, all over: the record goes without these numbers
            auto lf = mem<2, float>(keep(same & 1 ? q * 64 + 42 : q * 64)), v2 = mem<2, float>(keep(same & 1 ? q * 64 - 30 : q * 64)); vec3 dl = {bits(l.b) - l0, bits(l.c) - l0, bits(l.d) - l0};
            lf[9] = l0; recf[26] = l0; lf[10] = dl.x * e.a - dl.y * e.b; recf[11] = dl.y * e.c - dl.x * e.d; recf[27] = dl.y * f.a - dl.z * f.b; recf[29] = dl.z * f.c - dl.y * f.d;
            recf[7] = dv.x * e.a - dv.y * e.b; recf[8] = dv.y * e.c - dv.x * e.d; v2[24] = dv.y * f.a - dv.z * f.b; v2[25] = dv.z * f.c - dv.y * f.d;
            corners(rec, k); int near = least(z); wy = depth(b.word, near) | kind; m = last(near, c) | kind << 18;
#else
            slopes(recf, 3, e, f, du); slopes(recf, 6, e, f, dv);
            recf[9] = l0; recf[26] = l0; slopes(recf, 9, e, f, {bits(l.b) - l0, bits(l.c) - l0, bits(l.d) - l0});
            corners(rec, k); int near = least(z); wy = depth(b.word, near); m = last(near, c);
#endif
        }
    }
    m = keep(m); int used = m >> 16, s = fl >> 1, b0 = keep(bits_of(c.a0) >> 31 & s), b1 = keep(bits_of(c.a1) >> 31 & s);
    if ((b0 | b1) & 1) {
        Four z = vtx(i01, i23, 1);
        if ((z.a | z.b | z.c | z.d) >> 16 & (fl >> 2 | m >> 17) & 1) {
            p = vtx(i01, i23, 3); Four k = {p.a, b0 & 1 ? p.b : p.a, p.c, b1 & 1 ? p.d : p.a}; Box b(k); Corners c(p);
            if (!(b.empty & 1)) {
                mem<0, int> to(keep(used & 1 ? framei(1) + 64 * two : 0x20000 + 64 * q)); auto f = to.as<float>(); float d0 = to_float(z.a), first = d0 + 48.f;
                Edges e = edges(c.a0, c.x.x, c.y.x, c.x.y, c.y.y), g = edges(c.a1, c.x.y, c.y.y, c.x.z, c.y.z);
#if SREC
                shorts(f, first, e, g, {to_float(z.b) - d0, to_float(z.c) - d0, to_float(z.d) - d0});
                short_corners(to, k); int near = least(z) + BIAS, w = depth(b.word, near) | 3, n = last(near, c) | 3 << 18;
                if (used & 1) to[12] = n;
#else
                f[0] = first; f[17] = first; slopes(f, 0, e, g, {to_float(z.b) - d0, to_float(z.c) - d0, to_float(z.d) - d0});
                UNROLL for (int t = 0; t < 2; t++) {
                    int o = 17 * t; f[o + 3] = frame(2); f[o + 4] = 0; f[o + 5] = 0; f[o + 6] = frame(3); f[o + 7] = 0; f[o + 8] = 0; f[o + 9] = 1; f[o + 10] = 0; f[t ? 29 : 11] = 0;
                }
                corners(to, k); int near = least(z) + BIAS, w = depth(b.word, near), n = last(near, c);
                if (used & 1) { to[28] = n; to[12] = n; }
#endif
                oy = used & 1 ? w : oy; wy = used & 1 ? wy : w; m = used & 1 ? m : n;
            }
        }
    }
    rec.done(28, m); rec.done(12, m);
    mem<0, int>(keep(framei(0) + 2 * q))[0] = wy;
    if (keep(fl >> 2) & 1) mem<0, int>(keep(framei(4) + 2 * two))[0] = oy;
}

// ---- With the model's shadow on itself: the map of depths is drawn from the light, of a coarse model, and looked up at each vertex
// The coarse model's vertices. frame(): 0 .. 2 along the map: middle, times z, times x; 3 .. 6 across it: middle, times z, x, y; 7 .. 10 the depth: bias, times z, x, y; 15 as above
KERNEL(toon_light_vs)() {
    EXACT
    int i = index(); mem<2, float> r(i * 32); ring<int> out(framei(15) + i * 8); float x = r[0], y = r[1], z = r[2];
    int v = to_int(z * frame(1) + frame(0) + x * frame(2)), u = to_int(z * frame(4) + frame(3) + x * frame(5) + y * frame(6));
    out[0] = pack(u, v); out[1] = __tg_fcvti(z * frame(8) + frame(7) + x * frame(9) + y * frame(10)); r.as<int>().done(12, 0x20000);
}
PIXEL(toon_light_ps)(float x, float y) { int z = plane(0, x, y); emit(z, z); }
// Its pairs that the light sees from the front: a plane for the depth only
KERNEL(toon_light_setup)() {
    int q = index(); mem<2, int> rec(q * 64); int i01 = rec[0], i23 = rec[1]; Four p = vtx(i01, i23, 0); Corners c(p);
    int n0 = keep(c.a0 <= 0), n1 = keep(c.a1 <= 0), wy = keep(EMPTY), m = keep(FREE);
    if (!(n0 & n1 & 1)) {
        Four k = {p.a, n0 & 1 ? p.a : p.b, p.c, n1 & 1 ? p.a : p.d}; Box b(k);
        if (!(b.empty & 1)) {
#if SREC
            Four z = vtx(i01, i23, 1); float d0 = to_float(z.a);
            shorts(rec.as<float>(), d0, edges(c.a0, c.x.x, c.y.x, c.x.y, c.y.y), edges(c.a1, c.x.y, c.y.y, c.x.z, c.y.z), {to_float(z.b) - d0, to_float(z.c) - d0, to_float(z.d) - d0});
            short_corners(rec, k); int near = least(z); wy = depth(b.word, near) | 3; m = (near - 2 & 0xFFFF) | FINISHED | 3 << 18;
#else
            Four z = vtx(i01, i23, 1); float d0 = to_float(z.a); auto f = rec.as<float>(); f[0] = d0; f[17] = d0;
            slopes(f, 0, edges(c.a0, c.x.x, c.y.x, c.x.y, c.y.y), edges(c.a1, c.x.y, c.y.y, c.x.z, c.y.z), {to_float(z.b) - d0, to_float(z.c) - d0, to_float(z.d) - d0});
            corners(rec, k); int near = least(z); wy = depth(b.word, near); m = (near - 2 & 0xFFFF) | FINISHED;
#endif
        }
    }
    rec.done(28, m); rec.done(12, m); mem<0, int>(keep(framei(0) + 2 * q))[0] = wy;
}
// The model's vertices as in toon_vs, but the light is below 0 in the shadow too. frame(): 0 the map's texels a unit, 1 cos, 2 -sin, 3 sin, 4 .. 12 as there, 13 the outline's width, 14 how far off the surface the map is looked up
KERNEL(toon_vs_shadow)() {
    EXACT
    int i = index(); mem<2, float> r(i * 32); ring<int> out(framei(15) + i * 8); float px = r[0], py = r[1], pz = r[2], nx = r[3], ny = r[4], nz = r[5];
    float z = pz * frame(1) + 9.f + px * frame(2), x = pz * frame(3) + px * frame(1);
    float w = rcp(z), xw = x * w, yw = py * w, sx = xw * frame(5) + frame(4), sy = yw * frame(7) + frame(6);
    out[0] = pack(to_int(sx), to_int(sy)); float light = nx * frame(10) + ny * frame(11) + nz * frame(12);
    float ax = nx * frame(14) + px, ay = ny * frame(14) + py, az = nz * frame(14) + pz;      // as the light sees it, a little off the surface; the light comes from 45 degrees above
    float e = ax * frame(10) + az * frame(12), g = ay * frame(11), h = az * frame(10) - ax * frame(12);
    int v = __tg_fcvti(h * frame(0) + 32.f), u = __tg_fcvti((g - e) * frame(0) + 64.f), t = u + (v << 10);
    float d = to_float((uint)mem<0, int>((t & ~1) + sdram(MAP))[0] >> (t << 4 & 31)) + (e + g);      // below 0: something is nearer to the light
    out[2] = bits_of(light) | (bits_of(d) & 0x80000000);
    float qz = nz * frame(1) + nx * frame(2), qx = nz * frame(3) + nx * frame(1);
    out[1] = pack(to_int(w * frame(9) + frame(8)), qz + qx * xw + ny * yw < r[6]);
    out[3] = pack(to_int(qx * frame(13) + sx), to_int(sy - ny * frame(13)));
    r.as<int>().done(12, 0x20000);
}

// ---- A dance (VMD=, toonmesh.py): the CPU writes a matrix for each bone in every frame (MATS: 16 words, 12 used), a vertex goes with one bone or with two.
// r[7]: the first bone's place (halves, 12 bits), the second one's (12), the share of that one (1 / 128). The camera stands still: no turn in the vertex programs
enum { MATS = 0x1D4000 };
struct Bones {
    float m[12];
    INL Bones(int b) {
        EXACT
        mem<0, float> p((b & 0xFFF) + sdram(MATS)), q((b >> 12 & 0xFFF) + sdram(MATS)); float t = to_float(b >> 24) * .0078125f;
        UNROLL for (int k = 0; k < 12; k++) m[k] = p[k];
        if (b >> 24) { UNROLL for (int k = 0; k < 12; k++) m[k] = (q[k] - m[k]) * t + m[k]; }
    }
    INL float turn(int r, vec3 v) const { return m[r * 4] * v.x + m[r * 4 + 1] * v.y + m[r * 4 + 2] * v.z; }
    INL vec3 turn(vec3 v) const { return {turn(0, v), turn(1, v), turn(2, v)}; }
    INL vec3 place(vec3 v) const { return {turn(0, v) + m[3], turn(1, v) + m[7], turn(2, v) + m[11]}; }
};
KERNEL(toon_vs_dance)() {
    EXACT
    int i = index(); mem<2, float> r(i * 32); ring<int> out(framei(15) + i * 8); Bones b(r.as<int>()[7]); vec3 p = b.place({r[0], r[1], r[2]}), n = b.turn({r[3], r[4], r[5]});
    float w = rcp(p.z + 9.f), xw = p.x * w, yw = p.y * w, sx = xw * frame(5) + frame(4), sy = yw * frame(7) + frame(6);
    out[0] = pack(to_int(sx), to_int(sy)); float light = n.x * frame(10) + n.y * frame(11) + n.z * frame(12);
    float ax = n.x * frame(14) + p.x, ay = n.y * frame(14) + p.y, az = n.z * frame(14) + p.z, e = ax * frame(10) + az * frame(12), g = ay * frame(11), h = az * frame(10) - ax * frame(12);
    int v = __tg_fcvti(h * frame(0) + 32.f), u = __tg_fcvti((g - e) * frame(0) + 64.f), t = u + (v << 10);
    float d = to_float((uint)mem<0, int>((t & ~1) + sdram(MAP))[0] >> (t << 4 & 31)) + (e + g);
    out[2] = bits_of(light) | (bits_of(d) & 0x80000000);
    out[1] = pack(to_int(w * frame(9) + frame(8)), n.z + n.x * xw + n.y * yw < r[6]);
    out[3] = pack(to_int(n.x * frame(13) + sx), to_int(sy - n.y * frame(13)));
    r.as<int>().done(12, 0x20000);
}
KERNEL(toon_light_vs_dance)() {
    EXACT
    int i = index(); mem<2, float> r(i * 32); ring<int> out(framei(15) + i * 8); Bones b(r.as<int>()[3]); vec3 p = b.place({r[0], r[1], r[2]}); float x = p.x, y = p.y, z = p.z;
    int v = to_int(z * frame(1) + frame(0) + x * frame(2)), u = to_int(z * frame(4) + frame(3) + x * frame(5) + y * frame(6));
    out[0] = pack(u, v); out[1] = __tg_fcvti(z * frame(8) + frame(7) + x * frame(9) + y * frame(10)); r.as<int>().done(12, 0x20000);
}
