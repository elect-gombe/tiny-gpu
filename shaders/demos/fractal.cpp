// The shaders of syn/host/mcu/demos/julia.cpp and mandel.cpp, 640 x 480. A launch does 320 pixels, every second one of a row: first the even pixels of the even
// rows, each written to its 2 x 2 block; then, in three launches a pair of rows, the ones between: a pixel whose neighbours among the first have all one colour
// has it already, the others are computed.
// frame(): 0 x of the first pixel, 1 from pixel to pixel, 2 the set's c, y, 3 2.0, 4 4.0, 5 6 the set's c, x: frame(5) + frame(6) * the pixel's, 7 the row's y
// as integers: 8 the row that is written (its address in 16-bit halves), 9 the row of the first pixels (0: they are done now), 10 11 from there to the neighbours
// right and below (0: none), 12 the half of the word that stays (a mask), 13 the colours, 14 from the word to the other one that is written
#include "demos.h"

INL void turn(float &x, float &y, float cx) {
    float xx = x * x, yy = y * y, xy = x * y;
    y = xy * frame(3) + frame(2);
    x = xx - yy + cx;
}
// four turns, looked at once (who is out of the circle does not come back) -> may the whole warp go on?
INL bool four(float x, float y, float &nx, float &ny, float cx, int gone, int left) {
    nx = x; ny = y;
    turn(nx, ny, cx); turn(nx, ny, cx); turn(nx, ny, cx); turn(nx, ny, cx);
    int inside = (nx * nx + ny * ny <= frame(4)) | gone;
    return all_negative(inside * (left + 4));
}

template <int TURNS, bool BULBS> INL void fractal() {
    int i = index(), at = framei(8) + i * 2, near = framei(9);
    mem<0, int> out(at);
    int there = 0, have = 0;               // what is there; 1: the thread has its colour already
    if (!all_negative(-(int)(near == 0))) {
        int next = min(i + 1, 319) - i;                                      // (the last column's neighbour: itself)
        int a = near + i * 2, b = a + next * framei(10), down = framei(11);
        there = out[0];
        int c = mem<0, int>(a)[0], d = mem<0, int>(b)[0], e = mem<0, int>(a + down)[0], f = mem<0, int>(b + down)[0];
        have = ((((d ^ c) | (e ^ c) | (f ^ c)) & 0xFFFF) == 0);              // all the same
        if (all_negative(-have)) return;
    }
    float x = to_float(i) * frame(1) + frame(0), y = frame(7), cx = x * frame(6) + frame(5);
    int gone = have, turns = 0, left = -TURNS;       // gone: 1: done; left: the turns the others have done, less TURNS
    if (BULBS) {                           // the points of the big heart and of the round bulb left of it never leave: q (q + x - 1/4) <= y^2 / 4 with q = (x - 1/4)^2 + y^2, and (x + 1)^2 + y^2 <= 1/16
        float quarter = INV(4), u = x - quarter, yy = y * y, q = u * u + yy;
        int heart = (q + u) * q <= yy * quarter;
        float s = x + 1.0f;
        int never = heart | (s * s + yy <= quarter * quarter);
        gone |= never;
        turns = never ? TURNS : 0;
    }
    for (;;) {                             // four turns, each looked at
        int alive = gone ^ 1;
        turns = alive ? left + TURNS : turns;
        UNROLL for (int k = 0; k < 4; k++) {
            float n = x * x + y * y;
            turn(x, y, cx);
            alive &= n <= frame(4);
            turns += alive;
        }
        gone = alive ^ 1; left += 4;
        if (all_negative(-(int)(left * alive == 0))) break;          // less than 0: goes on
        for (;;) {                         // four turns, looked at once
            float x1, y1, x2, y2;
            if (!four(x, y, x1, y1, cx, gone, left)) break;          // one is out: the four again
            if (!four(x1, y1, x2, y2, cx, gone, left + 4)) { left += 4; x = x1; y = y1; break; }
            left += 8; x = x2; y = y2;
        }
    }
    int colour = mem<0, int>(framei(13) + turns * 2)[0];             // of so many turns, twice
    int mask = framei(12);
    colour = have ? there : (colour & ~mask) | (there & mask);
    out[0] = colour;
    mem<0, int>(at + framei(14))[0] = colour;
}
KERNEL(julia)() { fractal<64, false>(); }
KERNEL(mandel)() { fractal<128, true>(); }
