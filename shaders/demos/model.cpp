// The shaders of syn/host/mcu/demos/model.cpp (the demos model and, with dragon_vs, dragon). The pixel shader is knot_ps.
#include "demos.h"

// this demo's places (words), below the others'
enum { MESH = 0x0A0000, LIST = 0x0C0000, TURNED = 0x0D0000, MREC = 0x110000, MYTAB = 0x104000 };

// the vertex: turned, on the screen. frame(): 0 .. 8 the turn (rows x, y, z), 9 the eye's distance, 10 focal length (1/16 pixel), 11 12 the screen's middle,
// 13 the depth's factor, 14 (dragon) texels of the ball a unit of a normal's byte, 15 this launch's first vertex (an integer)
struct Turned {
    int sx, sy, d;
    INL Turned(float px, float py, float pz) {
        float rx = px * frame(0) + py * frame(1) + pz * frame(2), ry = px * frame(3) + py * frame(4) + pz * frame(5), rz = px * frame(6) + py * frame(7) + pz * frame(8);
        float w = rcp(rz + frame(9));
        sx = to_int(rx * frame(10) * w + frame(11)); sy = to_int(frame(12) - ry * frame(10) * w); d = to_int(w * frame(13) + 32767.0f);
    }
    INL void store(int i, float u, float v) const {
        mem<0, int> o(sdram(TURNED) + i * 16);
        mem<0, float> of = o.as<float>();
        o[0] = pack(sx, sy);
        of[1] = to_float(sx); of[2] = to_float(sy); of[3] = to_float(d); of[4] = u; of[5] = v;
        o[7] = d & 0xFFFF;
    }
};

// a vertex: place (3 floats), v << 16 | u (a place in the texture, 1/256; 32768 comes off both, see mesh.py)
KERNEL(model_vs)() {
    int i = index() + framei(15);
    mem<0, int> m(sdram(MESH) + i * 8);
    mem<0, float> f = m.as<float>();
    float px = f[0], py = f[1], pz = f[2]; int uv = m[3];
    Turned t(px, py, pz);
    t.store(i, to_float((uv & 0xFFFF) - 32768), to_float(((uint)uv >> 16) - 32768));
}

// a vertex: place (3 floats), the normal (a byte each, 128 is 0): the ball's picture, by the direction
KERNEL(dragon_vs)() {
    int i = index() + framei(15);
    mem<0, int> m(sdram(MESH) + i * 8);
    mem<0, float> f = m.as<float>();
    float px = f[0], py = f[1], pz = f[2]; int n = m[3];
    Turned t(px, py, pz);
    float nx = to_float((n & 255) - 128), ny = to_float((((uint)n >> 8) & 255) - 128), nz = to_float((((uint)n >> 16) & 255) - 128);
    float u = (nx * frame(0) + ny * frame(1) + nz * frame(2)) * frame(14), v = (nx * frame(3) + ny * frame(4) + nz * frame(5)) * frame(14);
    t.store(i, to_float(to_int(u)), to_float(to_int(0.0f - v)));
}

// the quad framei(3) + q. In the list: i0 | i1 << 16, i2 | i3 << 16; bit 15 of i0: seen from both sides. frame(4): +1 or -1, which way round a front face goes
KERNEL(model_setup)() {
    int q = index() + framei(3);
    mem<0, int> l(sdram(LIST) + q * 4);
    int a = l[0], b = l[1], both = (a >> 15) & 1;
    Corner p0(a & 0x7FFF, TURNED), p1((uint)a >> 16, TURNED), p2(b & 0xFFFF, TURNED), p3((uint)b >> 16, TURNED);
    quad_record<true>(q, MREC, MYTAB, p0, p1, p2, p3, 0.0f, true, 255.0f, frame(4), both);       // |area| < 16 (of 1/256 pixel^2): nothing to draw
}
