// The shaders of syn/host/mcu/demos/knot.cpp (and ridge.cpp).
#include "demos.h"

// a vertex of the mesh: turned, on the screen. frame(): 0 .. 8 the turn (rows x, y, z), 9 the eye's distance, 10 focal length, 11 12 the screen's middle,
// 13 the depth's factor, 14 texels of the ball, 15 this launch's first vertex (an integer)
KERNEL(knot_vs)() {
    int i = index() + framei(15);
    mem<0, float> m(sdram(DATA_AT) + i * 16);
    float px = m[0], py = m[1], pz = m[2], nx = m[3], ny = m[4], nz = m[5];
    float rx = px * frame(0) + py * frame(1) + pz * frame(2), ry = px * frame(3) + py * frame(4) + pz * frame(5), rz = px * frame(6) + py * frame(7) + pz * frame(8);
    float tx = nx * frame(0) + ny * frame(1) + nz * frame(2), ty = nx * frame(3) + ny * frame(4) + nz * frame(5), tz = nx * frame(6) + ny * frame(7) + nz * frame(8);
    float w = rcp(rz + frame(9));
    int sx = to_int(rx * frame(10) * w + frame(11)), sy = to_int(frame(12) - ry * frame(10) * w);
    int z = to_int(w * frame(13) + 32767.0f), u = to_int(tx * frame(14) + 8192.0f), v = to_int(8192.0f - ty * frame(14));
    mem<0, int> o(sdram(XFORMED) + i * 16);
    mem<0, float> of = o.as<float>();
    o[0] = pack(sx, sy);
    of[1] = to_float(sx); of[2] = to_float(sy); of[3] = to_float(z); of[4] = to_float(u); of[5] = to_float(v);
    o[6] = 6000.0f * INV(16384) < tz;           // faces away
    o[7] = z & 0xFFFF;
}

// a quad's record (ring q >> framei(0), corner q & framei(1); framei(2) rings - 1, framei(3) this launch's first quad); left out if all four corners face away
KERNEL(knot_setup)() {
    int q = index() + framei(3);
    int s = framei(0), last = framei(1), rings = framei(2);
    int ring = (uint)q >> s, c = q & last, nr = (ring + 1) & rings, nc = (c + 1) & last;
    Corner p0((ring << s) + c), p1((nr << s) + c), p2((nr << s) + nc), p3((ring << s) + nc);
    quad_record(q, RREC + 64 * 32, YTAB + 64, p0, p1, p2, p3, 0.0f, !(p0.mark & p1.mark & p2.mark & p3.mark));     // (after the floor's 64 pairs)
}

// depth, and a place in the texture, each a plane over the screen: a + b dx + c dy
INL int plane(int k, float x, float y) { return to_int(tri(k) + x * tri(k + 1) + y * tri(k + 2)); }
PIXEL(knot_ps)(float x, float y) {
    int z = plane(0, x, y), u = plane(3, x, y), v = plane(6, x, y);
    emit(tex(u, v), z);
}
