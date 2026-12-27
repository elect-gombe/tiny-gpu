/* A torus knot that turns over a moving floor, at 640 x 480. The knot shines: each pixel looks up, by the direction its surface faces, in a picture of a lit ball
   ("matcap": light, highlight and rim in one texture read, with no lighting in the shader). The CPU makes the mesh, the texture and every frame's triangles; the
   GPU draws with knot_ps.s. No host, no data. docs/demos.md */
#define NAME4 "knot"
#define CLEAR 0x0865
#include "raster.h"

#define NU 64                           /* the knot: rings along it */
#define NV 8                            /* corners a ring */
#define NF 8                            /* the floor: NF x NF squares */

typedef struct { int x, y, z, nx, ny, nz; } Vert;               /* place in 1/256, normal in 1/16384 */
#ifdef HOST
static Vert mesh_mem[NU * NV]; static Scr turned_mem[NU * NV];
#define mesh mesh_mem
#define turned turned_mem
#else
#define mesh ((Vert *)0x7C0000)         /* not in .bss: the program's image is what the loader has to bring */
#define turned ((Scr *)0x7D0000)
#endif

static void unit(int *a) {              /* -> length 16384 */
    int x = a[0], y = a[1], z = a[2];
    while (x > 16383 || x < -16383 || y > 16383 || y < -16383 || z > 16383 || z < -16383) { x >>= 1; y >>= 1; z >>= 1; }
    int l = root(x * x + y * y + z * z); if (!l) l = 1;
    a[0] = sdiv(x * 16384, l); a[1] = sdiv(y * 16384, l); a[2] = sdiv(z * 16384, l);
}
static void cross(const int *a, const int *b, int *c) {
    c[0] = (a[1] >> 2) * (b[2] >> 2) - (a[2] >> 2) * (b[1] >> 2); c[1] = (a[2] >> 2) * (b[0] >> 2) - (a[0] >> 2) * (b[2] >> 2); c[2] = (a[0] >> 2) * (b[1] >> 2) - (a[1] >> 2) * (b[0] >> 2);
}
static void curve(int t, int *p) {      /* the (2,3) knot; t: NU steps a turn, in 1/256 */
    int a = t >> 6, r = 2 * 16384 + isin(3 * a + 64);                        /* (NU = 64: a step is 4 of isin's 256) */
    p[0] = (r >> 7) * isin(2 * a + 64) >> 7; p[1] = (r >> 7) * isin(2 * a) >> 7; p[2] = isin(3 * a) * 5 >> 2;
}
static void make_mesh(void) {
    for (int i = 0; i < NU; i++) {
        int p[3], q[3], o[3], t[3], b[3], n[3];
        curve(i << 8, p); curve((i + 1) << 8, q); curve((i + NU - 1) << 8, o);
        for (int d = 0; d < 3; d++) t[d] = q[d] - o[d];
        unit(t); cross(t, p, b); unit(b); cross(b, t, n); unit(n);
        for (int j = 0; j < NV; j++) {
            Vert *v = &mesh[i * NV + j]; int c = isin(j * (256 / NV) + 64), s = isin(j * (256 / NV)), m[3], at[3];
            for (int d = 0; d < 3; d++) { m[d] = (n[d] * c + b[d] * s) >> 14; at[d] = (p[d] >> 6) + (m[d] * 140 >> 14); }        /* 1/256: the knot's radius 1 .. 3, the tube's .55 */
            v->x = at[0]; v->y = at[1]; v->z = at[2]; v->nx = m[0]; v->ny = m[1]; v->nz = m[2];
        }
    }
}
static u32 texel(int x, int y) {
    if (x >= 64) return ((x >> 3) + (y >> 3)) & 1 ? rgb(70, 80, 105) : rgb(30, 34, 50);        /* the floor */
    int nx = (x - 32) * 546, ny = (32 - y) * 546;                                               /* 1/16384: 30 texels from the middle are 1 */
    int r2 = (nx >> 7) * (nx >> 7) + (ny >> 7) * (ny >> 7), nz = r2 < 16384 ? root((u32)(16384 - r2) << 14) : 0;        /* nz: towards the eye */
    int dif = (-nx * 8500 + ny * 10500 + nz * 9400) >> 14; if (dif < 0) dif = 0;                /* light from up left, in front */
    int h = (-nx * 5200 + ny * 6400 + nz * 14100) >> 14; if (h < 0) h = 0; if (h > 16384) h = 16384;
    for (int k = 0; k < 5; k++) h = h * h >> 14;                                                /* h^32: the highlight */
    int rim = 16384 - nz; rim = rim * (rim >> 2) >> 12; rim = rim * (rim >> 2) >> 12;
    int sp = h * 255 >> 14;
    return rgb(30 + (dif * 215 >> 14) + sp + (rim * 40 >> 14), 10 + (dif * 110 >> 14) + sp + (rim * 110 >> 14), 24 + (dif * 30 >> 14) + sp + (rim * 230 >> 14));
}
/* ---- the camera: looks along z at the origin, from 9 back; focal length 560 pixels */
static void project(int x, int y, int z, Scr *s) {
    z += 9 * ONE; if (z < 4 * ONE) z = 4 * ONE;
    s->x = W * 8 + sdiv(x * 8960, z); s->y = H * 8 - sdiv(y * 8960, z);
    s->d = 65535 - (int)udiv(4 * ONE * 65535u, z); if (s->d < 16) s->d = 16; if (s->d > 65000) s->d = 65000;
}

static void setup(void) { make_mesh(); }
static void scene(u32 frame) {
    /* the floor, coming towards the eye: each square shows two by two squares of its part of the texture, further along every frame */
    int off = (frame & 15) << 8;
    for (int i = 0; i < NF; i++) for (int j = 0; j < NF; j++) {
        Scr v[4];
        for (int k = 0; k < 4; k++) {
            int dx = k == 1 || k == 2, dz = k >= 2;
            project((i - NF / 2 + dx) * 2 * ONE, -4 * ONE, (j - 2 + dz) * 2 * ONE, &v[k]);
            v[k].u = (64 + 8 + dx * 16) << 8; v[k].v = (8 + dz * 16) * 256 + off;
        }
        quad(&v[0], &v[1], &v[2], &v[3]);
    }
    /* the knot, turned about y and then about x */
    int a = frame * 2, b = isin(frame) >> 9, ca = isin(a + 64), sa = isin(a), cb = isin(b + 64), sb = isin(b);
    for (int i = 0; i < NU * NV; i++) {
        const Vert *m = &mesh[i]; Scr *s = &turned[i];
        int x = (m->x * ca + m->z * sa) >> 14, z = (m->z * ca - m->x * sa) >> 14, y = (m->y * cb - z * sb) >> 14; z = (z * cb + m->y * sb) >> 14;
        int nx = (m->nx * ca + m->nz * sa) >> 14, nz = (m->nz * ca - m->nx * sa) >> 14, ny = (m->ny * cb - nz * sb) >> 14; nz = (nz * cb + m->ny * sb) >> 14;
        project(x, y, z, s);
        s->u = (32 << 8) + (nx * 29 >> 6); s->v = (32 << 8) - (ny * 29 >> 6); s->nz = nz;
    }
    for (int i = 0; i < NU; i++) for (int j = 0; j < NV; j++) {
        int i1 = (i + 1) & (NU - 1), j1 = (j + 1) & (NV - 1);
        const Scr *v0 = &turned[i * NV + j], *v1 = &turned[i1 * NV + j], *v2 = &turned[i1 * NV + j1], *v3 = &turned[i * NV + j1];
        if (v0->nz > 6000 && v1->nz > 6000 && v2->nz > 6000 && v3->nz > 6000) continue;        /* faces away */
        quad(v0, v1, v2, v3);
    }
}
