// The shaders of syn/host/mcu/demos/terrain.cpp. The pixel shader is knot_ps.
#include "demos.h"

// the point i of the grid (row i >> 5, 32 a row) from the heights, on the screen. frame(): 0 z of the nearest row, 1 x of the first column, 2 a cell, 3 focal length,
// 4 5 the screen's middle and horizon, 6 the eye's height, 7 8 the depth's factor and offset.
// Data (words): the heights, 64 a row (integers); from +2048 the water's ripple along x, from +2112 along z
KERNEL(terrain_vs)() {
    int i = index(), col = i & 31, row = (uint)i >> 5;
    mem<0, int> hm(sdram(DATA_AT) + (row << 7) + col * 2), rx(sdram(DATA_AT + 2048) + col * 2), rz(sdram(DATA_AT + 2112) + row * 2);
    int h = hm[0], hx = hm[1], hz = hm[64], ripple = rx[0] + rz[0];
    bool water = h < 170;
    float f = to_float(h);
    float slope = (f - to_float(hx)) * INV(8) + (f - to_float(hz)) * INV(8) * INV(2);
    int light = water ? ripple + 13 : to_int(slope + 13.0f);
    light = min(max(light, 0), 23);
    int kind = water ? 0 : 1 + (559 < h) + (899 < h);      // water, grass, rock, snow
    float y = to_float(water ? 170 : h);                   // water lies flat
    float z = to_float(row) * frame(2) + frame(0), x = to_float(col) * frame(2) + frame(1);
    float w = rcp(z);
    int sx = to_int(x * frame(3) * w + frame(4)), sy = to_int(frame(5) - (y - frame(6)) * frame(3) * w), d = to_int(w * frame(7) + frame(8));
    int far = min(max(to_int((z - 4096.0f) * INV(128)), 0), 62);
    mem<0, int> o(sdram(XFORMED - 0x6000) + i * 16);       // the points: word 0x142000
    mem<0, float> of = o.as<float>();
    o[0] = pack(sx, sy);
    of[1] = to_float(sx); of[2] = to_float(sy); of[3] = to_float(d); of[4] = to_float(light << 8); of[5] = to_float(far << 8);
    o[6] = kind;
    o[7] = d & 0xFFFF;
}

// the quad whose first point is q (the last point of a row starts none); the highest kind of its four points picks the part of the texture
KERNEL(terrain_setup)() {
    int q = index();
    Corner p0(q, XFORMED - 0x6000), p1(q + 1, XFORMED - 0x6000), p2(q + 33, XFORMED - 0x6000), p3(q + 32, XFORMED - 0x6000);
    int kind = max(max(max(p0.mark, p1.mark), p2.mark), p3.mark);
    quad_record(q, RREC, YTAB, p0, p1, p2, p3, to_float(((kind & 3) << 13) + 1024), (q & 31) < 31);
}
