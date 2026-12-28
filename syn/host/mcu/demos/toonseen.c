/* toonmesh.py's helper: draws the turning model as toon.cpp's programs do, all 256 places of the turn, and counts the pixels of the picture that each triangle has: itself and as outline.
   Compiled when it is needed (cc -O2 -shared) */
#include <math.h>
#include <stdlib.h>
#include <string.h>
#define W 640
#define H 480
/* p, n: vertices and their normals; t: triangles; kind: 1 both sides, 2 outline; width: the outline's, pixels; za, zb: 1 / distance of depth 0 and 1; bias: how much further away the outline is (0 .. 1)
   poses: places and normals in every frame of a motion, (turns, nv, 6), drawn as they are; 0: the turn
   -> body, line: pixels in all places of the turn; limit[v]: how far a normal goes away from the eye where the outline beside it is seen (toon_vs.s) */
void seen(int nv, const double *p, const double *n, int nt, const int *t, const int *kind, double dist, double width, double za, double zb, double bias, int turns, long *body, long *line, double *limit, const float *poses) {
    double *s = malloc(nv * 7 * sizeof *s); float *z = malloc(W * H * sizeof *z); int *id = malloc(W * H * sizeof *id); char *had = malloc(nt);
    for (int f = 0; f < turns; f++) {
        double a = poses ? 0 : 2 * M_PI * f / turns, c = cos(a), q = sin(a);
        for (int i = 0; i < nv; i++) {
            double P[3], N[3]; const float *m = poses ? poses + ((size_t)f * nv + i) * 6 : 0; for (int j = 0; j < 3; j++) P[j] = m ? m[j] : p[3 * i + j], N[j] = m ? m[3 + j] : n[3 * i + j]; double *S = s + 7 * i, X = P[0] * c + P[2] * q, Z = P[2] * c - P[0] * q + dist, r = 1 / Z, nx = N[0] * c + N[2] * q, nz = N[2] * c - N[0] * q;
            S[0] = trunc(16 * (320 + 560 * X * r)); S[1] = trunc(16 * (240 - 560 * P[1] * r)); S[2] = (r - za) / (zb - za);
            S[3] = trunc(16 * (320 + 560 * X * r + nx * width)); S[4] = trunc(16 * (240 - 560 * P[1] * r - N[1] * width)); S[5] = nz + nx * X * r + N[1] * P[1] * r;
        }
        for (int i = 0; i < W * H; i++) z[i] = 1e9f, id[i] = -1;
        for (int k = 0; k < nt; k++) {
            const double *v[3] = {s + 7 * t[3 * k], s + 7 * t[3 * k + 1], s + 7 * t[3 * k + 2]}; double ar = (v[1][0] - v[0][0]) * (v[2][1] - v[0][1]) - (v[1][1] - v[0][1]) * (v[2][0] - v[0][0]); int o = 0;
            if (ar == 0) continue;
            if (ar < 0 && !(kind[k] & 1)) { if (!(kind[k] & 2)) continue; o = 3; ar = (v[1][3] - v[0][3]) * (v[2][4] - v[0][4]) - (v[1][4] - v[0][4]) * (v[2][3] - v[0][3]); if (ar == 0) continue; }
            double x0 = v[0][o], y0 = v[0][o + 1], x1 = v[1][o], y1 = v[1][o + 1], x2 = v[2][o], y2 = v[2][o + 1], lo, hi;
            lo = fmin(x0, fmin(x1, x2)); hi = fmax(x0, fmax(x1, x2)); int ax = fmax(0, ceil((lo - 8) / 16)), bx = fmin(W - 1, floor((hi - 8) / 16));
            lo = fmin(y0, fmin(y1, y2)); hi = fmax(y0, fmax(y1, y2)); int ay = fmax(0, ceil((lo - 8) / 16)), by = fmin(H - 1, floor((hi - 8) / 16));
            for (int y = ay; y <= by; y++) for (int x = ax; x <= bx; x++) {
                double px = 16 * x + 8 - x0, py = 16 * y + 8 - y0, w1 = (px * (y2 - y0) - py * (x2 - x0)) / ar, w2 = (py * (x1 - x0) - px * (y1 - y0)) / ar;
                if (w1 < 0 || w2 < 0 || w1 + w2 > 1) continue;
                float d = v[0][2] + w1 * (v[1][2] - v[0][2]) + w2 * (v[2][2] - v[0][2]) + (o ? bias : 0);
                if (d < z[y * W + x]) { z[y * W + x] = d; id[y * W + x] = 2 * k + (o != 0); }
            }
        }
        memset(had, 0, nt);
        for (int i = 0; i < W * H; i++) if (id[i] >= 0) { int k = id[i] >> 1; if (id[i] & 1) line[k]++, had[k] = 1; else body[k]++; }
        for (int k = 0; k < nt; k++) if (had[k]) { int b = t[3 * k]; for (int j = 1; j < 3; j++) if (s[7 * t[3 * k + j] + 5] < s[7 * b + 5]) b = t[3 * k + j]; if (s[7 * b + 5] > limit[b]) limit[b] = s[7 * b + 5]; }
    }
    free(s); free(z); free(id); free(had);
}
