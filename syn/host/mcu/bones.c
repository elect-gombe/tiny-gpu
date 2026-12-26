/* What a motion costs on rv_pipe.sv: BONES bones: two keys' rotations (Q14) mixed and brought back to length 1, the parent's rotation and place applied, a 3 x 4 matrix of 32-bit floats written.
   Fixed point, no division; the words of OUT are read by test_bones.py */
typedef int i32; typedef unsigned u32; typedef short i16;
#define BONES 125
#define IO ((volatile u32 *)0x80000000)
typedef struct { i16 q[4]; } key;                       /* Q14 */
typedef struct { i16 off[3]; i16 parent; } bone;        /* the rest place against the parent's, Q8 */
typedef struct { i32 q[4]; i32 p[3]; i32 pad; } pose;   /* Q28, Q16 */
extern const key K0[BONES], K1[BONES]; extern const bone B[BONES];
static pose P[BONES];
u32 OUT[BONES][12] __attribute__((aligned(32)));
static inline i32 mh(i32 a, i32 b) { return (i32)((long long)a * b >> 32); }
#ifndef FLT
#define FLT __attribute__((noinline))
#endif
static FLT u32 flt(i32 v, int q) {                   /* v / 2^q as a float (cut off) */
    if (!v) return 0;
    u32 s = v < 0 ? 1u << 31 : 0, m = v < 0 ? -v : v; int e = 158 - q;
    if (!(m >> 16)) { m <<= 16; e -= 16; } if (!(m >> 24)) { m <<= 8; e -= 8; } if (!(m >> 28)) { m <<= 4; e -= 4; } if (!(m >> 30)) { m <<= 2; e -= 2; } if (!(m >> 31)) { m <<= 1; e--; }
    return s | (u32)e << 23 | (m << 1) >> 9;
}
int main(void) {
    i32 t = 5000;                                       /* Q14 */
    IO[1] = 1;
    for (int i = 0; i < BONES; i++) {
        const key *a = &K0[i], *b = &K1[i]; i32 q[4], n = 0, d = 0;
        for (int k = 0; k < 4; k++) d += a->q[k] * b->q[k] >> 2;
        i32 u = d < 0 ? -t : t;
        for (int k = 0; k < 4; k++) { q[k] = (a->q[k] * (16384 - t) + b->q[k] * u) >> 1; n += mh(q[k], q[k]); }     /* Q27; n: Q22 */
        i32 r = 1 << 28;                                /* 1 / sqrt(n), Q28, three steps from 1 */
        for (int k = 0; k < 3; k++) { i32 x = mh(r, r); r = mh(r, (3 << 28) - (mh(n << 8, x) << 6)) << 3; }          /* r (3 - n r^2) / 2 */
        for (int k = 0; k < 4; k++) q[k] = mh(q[k], r) << 5;                                                         /* Q28 */
        pose *o = &P[i]; i32 px = B[i].off[0] << 8, py = B[i].off[1] << 8, pz = B[i].off[2] << 8;
        if (B[i].parent >= 0) {
            const pose *g = &P[B[i].parent]; i32 x = g->q[0], y = g->q[1], z = g->q[2], w = g->q[3];
            o->q[0] = (mh(w, q[0]) + mh(x, q[3]) + mh(y, q[2]) - mh(z, q[1])) << 4; o->q[1] = (mh(w, q[1]) - mh(x, q[2]) + mh(y, q[3]) + mh(z, q[0])) << 4;
            o->q[2] = (mh(w, q[2]) + mh(x, q[1]) - mh(y, q[0]) + mh(z, q[3])) << 4; o->q[3] = (mh(w, q[3]) - mh(x, q[0]) - mh(y, q[1]) - mh(z, q[2])) << 4;
            px <<= 8; py <<= 8; pz <<= 8;                                                                              /* Q24 */
            i32 cx = (mh(y, pz) - mh(z, py)) << 5, cy = (mh(z, px) - mh(x, pz)) << 5, cz = (mh(x, py) - mh(y, px)) << 5;    /* v + w c + q x c, c = 2 q x v */
            px += (mh(w, cx) + mh(y, cz) - mh(z, cy)) << 4; py += (mh(w, cy) + mh(z, cx) - mh(x, cz)) << 4; pz += (mh(w, cz) + mh(x, cy) - mh(y, cx)) << 4;
            px = g->p[0] + (px >> 8); py = g->p[1] + (py >> 8); pz = g->p[2] + (pz >> 8);
        } else for (int k = 0; k < 4; k++) o->q[k] = q[k];
        o->p[0] = px; o->p[1] = py; o->p[2] = pz;
        i32 x = o->q[0], y = o->q[1], z = o->q[2], w = o->q[3];
        i32 xx = mh(x, x), yy = mh(y, y), zz = mh(z, z), xy = mh(x, y), xz = mh(x, z), yz = mh(y, z), wx = mh(w, x), wy = mh(w, y), wz = mh(w, z);   /* Q24 */
        u32 *m = OUT[i];
        m[0] = flt((1 << 23) - yy - zz, 23); m[1] = flt(xy - wz, 23); m[2] = flt(xz + wy, 23); m[3] = flt(px, 16);
        m[4] = flt(xy + wz, 23); m[5] = flt((1 << 23) - xx - zz, 23); m[6] = flt(yz - wx, 23); m[7] = flt(py, 16);
        m[8] = flt(xz - wy, 23); m[9] = flt(yz + wx, 23); m[10] = flt((1 << 23) - xx - yy, 23); m[11] = flt(pz, 16);
    }
    IO[1] = 2;
    for (u32 a = 0; a < 0x8000; a += 32) *(volatile u32 *)(0x40000000 + a) = 0;     /* everything back to the SDRAM */
    IO[255] = 0; for (;;) ;
}
