/* A small desktop and a few 3D things through tg_draw.c on the simulated circuit, and the same draw calls by a plain renderer in double precision (ref(): no clipping, no fixed point, no passes: every pixel
 * against every triangle by homogeneous edge functions, in the order of the calls) -> how far the pictures are apart. test_draw DIR SIMULATOR SHADERS [scene] */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../user/tg_draw.h"
#include "ws_sim.h"
#ifndef ON_LINUX				/* (linux/t_scene.c takes the scenes for the kernel driver) */
#define WINSYS(v) tg_winsys_sim(v[1], v[2])
#endif
#ifndef TG_W
#define TG_W 640			/* (run.sh: SIZE=WxH) */
#define TG_H 480
#endif
enum { W = TG_W, H = TG_H };
struct v { float p[3], uv[2]; u32 c; };
#define DIE(x) do { int r_ = (x); if (r_) { printf("%s: %d\n", #x, r_); exit(1); } } while (0)

static struct tg_ctx *cx; static struct tg_bo vb, fb; static struct v *vv; static u32 nv; static u32 *tex_px[8]; static struct tg_texture tx[8]; static int ntx;
static struct { struct tg_state s; u32 at, n; int t, linear, flat; uint16_t *ix; } call_[256]; static int nc; static float bg[3];
static struct tg_shader *vert, *tex, *tex_b, *tint, *tint_b, *col, *col_b, *near_;

#ifndef ON_LINUX
/* ---- the plain renderer */
static double pic[H][W][3], dep[H][W]; static unsigned char edge[H][W];		/* edge: too near to a triangle's edge (or two depths alike) to say what is right */
static void texel(const struct tg_texture *t, const u32 *q, int x, int y, double *o) { x = ((x % (int)t->w) + t->w) % t->w; y = ((y % (int)t->h) + t->h) % t->h; for (int k = 0; k < 4; k++) o[k] = (q[y * t->w + x] >> 8 * k & 255) / 255.; }
static void ref(void)
{
	for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { for (int k = 0; k < 3; k++) pic[y][x][k] = bg[k]; dep[y][x] = 1; }
	for (int c = 0; c < nc; c++) {
		const struct tg_state *s = &call_[c].s; const float *vp = s->viewport; const u32 *mu = s->vs_push; float mm[16]; memcpy(mm, mu, 64);
		for (u32 t = 0; t < call_[c].n; t += 3) {
			struct v v[3]; for (int j = 0; j < 3; j++) v[j] = vv[call_[c].ix ? call_[c].ix[t + j] : call_[c].at + t + j]; double p[3][4], M[3][3], I[3][3], det, area, px[3][2]; int front;
			for (int j = 0; j < 3; j++) { double q[4]; for (int r = 0; r < 4; r++) q[r] = mm[r] * (double)v[j].p[0] + mm[4 + r] * (double)v[j].p[1] + mm[8 + r] * (double)v[j].p[2] + mm[12 + r];
				p[j][0] = q[3] * (vp[0] + vp[2] / 2) + q[0] * vp[2] / 2; p[j][1] = q[3] * (H - vp[1] - vp[3] / 2) - q[1] * vp[3] / 2; p[j][2] = q[2]; p[j][3] = q[3]; M[0][j] = p[j][0]; M[1][j] = p[j][1]; M[2][j] = p[j][3]; px[j][0] = p[j][0] / q[3]; px[j][1] = p[j][1] / q[3]; }
			det = M[0][0] * (M[1][1] * M[2][2] - M[1][2] * M[2][1]) - M[0][1] * (M[1][0] * M[2][2] - M[1][2] * M[2][0]) + M[0][2] * (M[1][0] * M[2][1] - M[1][1] * M[2][0]);
			if (fabs(det) < 1e-9) continue;
			for (int a = 0; a < 3; a++) for (int b = 0; b < 3; b++) I[a][b] = (M[(b + 1) % 3][(a + 1) % 3] * M[(b + 2) % 3][(a + 2) % 3] - M[(b + 1) % 3][(a + 2) % 3] * M[(b + 2) % 3][(a + 1) % 3]) / det;
			front = (det < 0) != !!s->front_cw; if (s->cull && (s->cull == TG_CULL_FRONT) == front) continue;
			area = 0; if (p[0][3] > 0 && p[1][3] > 0 && p[2][3] > 0) area = fabs((px[1][0] - px[0][0]) * (px[2][1] - px[0][1]) - (px[2][0] - px[0][0]) * (px[1][1] - px[0][1]));
			for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
				double X = x + .5, Y = y + .5, l[3], w = 0, z = 0, a[6] = { 0 }, o[4], src[4], da = 1; int in = 1, nearly = 0;
				if (s->scissor_on && (x < s->scissor[0] || x >= s->scissor[0] + s->scissor[2] || H - 1 - y < s->scissor[1] || H - 1 - y >= s->scissor[1] + s->scissor[3])) continue;
				if (x < vp[0] || x >= vp[0] + vp[2] || H - 1 - y < vp[1] || H - 1 - y >= vp[1] + vp[3]) continue;
				for (int j = 0; j < 3; j++) { l[j] = I[j][0] * X + I[j][1] * Y + I[j][2]; double g = hypot(I[j][0], I[j][1]); if (l[j] < 0) in = 0; if (fabs(l[j]) < .1 * g) nearly = 1; w += l[j]; }
				if (!in && !nearly) continue;
				for (int j = 0; j < 3; j++) if (l[j] < -.1 * hypot(I[j][0], I[j][1])) nearly = 0, in = 0;
				if (!in && !nearly) continue;
				if (w <= 0) continue;					/* (w here: 1 / w of the pixel) */
				for (int j = 0; j < 3; j++) { double b = l[j] / w; z += b * p[j][2]; for (int k = 0; k < 2; k++) a[k] += b * v[j].uv[k]; for (int k = 0; k < 4; k++) a[2 + k] += (call_[c].flat ? j == 0 : b) * (v[j].c >> 8 * k & 255) / 255.; }
				z *= w; if (z < -1 || z > 1) continue;
				if (fabs(z) > .9999) nearly = 1;
				z = z / 2 + .5; for (int k = 0; k < 4; k++) o[k] = a[2 + k];
				if (call_[c].t >= 0) {
					const struct tg_texture *q = tx + call_[c].t; const u32 *tp = tex_px[call_[c].t]; struct tg_texture lv = *q; double tt[4];
					if (q->levels > 1) {				/* (the level as the driver takes it: by the triangle's area) */
						double g = fabs((v[1].uv[0] - v[0].uv[0]) * (double)(v[2].uv[1] - v[0].uv[1]) - (v[2].uv[0] - v[0].uv[0]) * (double)(v[1].uv[1] - v[0].uv[1])) * q->w * q->h / area; int n = g > 1 ? (int)(.5 * log2(g) + .5) : 0;
						n = n < (int)q->levels ? n : (int)q->levels - 1; tp = (const u32 *)((const char *)q->bo.map + q->at[n]); lv.w = q->w >> n ? q->w >> n : 1; lv.h = q->h >> n ? q->h >> n : 1; }
					if (call_[c].linear) {
						double u = a[0] * lv.w - .5, w_ = a[1] * lv.h - .5, fu = u - floor(u), fv = w_ - floor(w_), k4[4][4]; for (int j = 0; j < 4; j++) texel(&lv, tp, (int)floor(u) + (j & 1), (int)floor(w_) + (j >> 1), k4[j]);
						for (int k = 0; k < 4; k++) tt[k] = (k4[0][k] * (1 - fu) + k4[1][k] * fu) * (1 - fv) + (k4[2][k] * (1 - fu) + k4[3][k] * fu) * fv;
					} else texel(&lv, tp, (int)floor(a[0] * lv.w), (int)floor(a[1] * lv.h), tt);
					for (int k = 0; k < 4; k++) o[k] *= tt[k];
				}
				if (nearly) { edge[y][x] = 1; if (!in) continue; }
				if (s->depth_test) { if (fabs(z - dep[y][x]) < 2e-4) edge[y][x] = 1; if (z >= dep[y][x]) continue; dep[y][x] = z; }
				memcpy(src, o, sizeof src); da = o[3];
				for (int k = 0; k < 3; k++) { double f[4] = { 0, 1, da, 1 - da }; pic[y][x][k] = s->blend ? src[k] * f[s->src] + pic[y][x][k] * f[s->dst] : src[k]; pic[y][x][k] = fmin(1, fmax(0, pic[y][x][k])); }
			}
		}
	}
}

#endif
/* ---- the scene */
static u32 rgba(double r, double g, double b, double a) { return (u32)(r * 255 + .5) | (u32)(g * 255 + .5) << 8 | (u32)(b * 255 + .5) << 16 | (u32)(a * 255 + .5) << 24; }
static void V(double x, double y, double z, double u, double v, u32 c) { vv[nv++] = (struct v){ { x, y, z }, { u, v }, c }; }
static void quad(double x0, double y0, double x1, double y1, double u0, double v0, double u1, double v1, u32 a, u32 b) { V(x0, y0, 0, u0, v0, a); V(x1, y0, 0, u1, v0, a); V(x1, y1, 0, u1, v1, b); V(x0, y0, 0, u0, v0, a); V(x1, y1, 0, u1, v1, b); V(x0, y1, 0, u0, v1, b); }
static const float PIX[16] = { 2.f / W, 0, 0, 0, 0, -2.f / H, 0, 0, 0, 0, 1, 0, -1, 1, 0, 1 };		/* pixels from the top left corner */
static struct tg_state st(const float *m, struct tg_shader *f, struct tg_shader *b, int t)
{
	struct tg_state s = { .vs = vert, .fs = f, .fs_blend = b, .viewport = { 0, 0, W, H }, .depth_range = { 0, 1 }, .vbo = { &vb } };
	memcpy(s.vs_push, m, 64); for (int j = 0; j < 4; j++) s.tex_coord[j] = -1; if (t >= 0) s.tex[0] = tx + t, s.tex_coord[0] = 0; return s;
}
static void draw(struct tg_state s, u32 at, int t, int linear) { int f = s.fs == tint; call_[nc].s = s; call_[nc].at = at; call_[nc].n = nv - at; call_[nc].t = t; call_[nc].linear = linear; call_[nc++].flat = f; DIE(tg_draw(cx, &s, TG_TRIANGLES, at, nv - at, 0)); }
/* a strip or fan, or triangles, with an index: written out for ref() by the rules of OpenGL */
static double rnd(double a, double b) { static unsigned long long x = 88172645463325252ull; extern unsigned seed_; if (seed_) { x += seed_ * 0x9E3779B97F4A7C15ull; seed_ = 0; } x ^= x << 13; x ^= x >> 7; x ^= x << 17; return a + (b - a) * ((x >> 20) % 100003) / 100003.; }
unsigned seed_;
static void draw_index(struct tg_state s, int mode, int n, const uint16_t *ix, int t)
{
	uint16_t *q = malloc(2 * 3 * n); int m = 0;
	for (int k = 0; mode == TG_TRIANGLES ? 3 * k + 2 < n : k + 2 < n; k++) { int a = mode == TG_TRIANGLES ? 3 * k : mode == TG_TRIANGLE_FAN ? 0 : k & 1 ? k + 1 : k, b = mode == TG_TRIANGLES ? 3 * k + 1 : mode == TG_TRIANGLE_FAN ? k + 1 : k & 1 ? k : k + 1, c = mode == TG_TRIANGLES ? 3 * k + 2 : k + 2; q[m++] = ix[a]; q[m++] = ix[b]; q[m++] = ix[c]; }
	call_[nc].s = s; call_[nc].at = 0; call_[nc].n = m; call_[nc].t = t; call_[nc].linear = 1; call_[nc].ix = q; call_[nc++].flat = 0; DIE(tg_draw(cx, &s, mode, 0, n, ix));
}
static int texture(int w, int h, u32 (*f)(int, int), int mip) { u32 *q = malloc(4 * w * h); for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) q[y * w + x] = f(x, y); DIE(tg_texture_create(cx, tx + ntx, w, h, q, mip)); tex_px[ntx] = q; return ntx++; }
static u32 t_check(int x, int y) { int k = (x >> 3 ^ y >> 3) & 1; return rgba(k ? .95 : .25, k ? .8 : .35, k ? .3 : .7, 1); }
static u32 t_win(int x, int y) { return y < 12 ? rgba(.2, .3, .55, 1) : (y % 10 == 4 || y % 10 == 5) && x > 8 && x < 8 + (y / 10 * 37) % 100 + 15 ? rgba(.15, .15, .2, 1) : rgba(.95, .95, .92, 1); }
static u32 t_shadow(int x, int y) { double d = fmax(fabs(x - 15.5), fabs(y - 15.5)) / 16; return rgba(0, 0, 0, d < .6 ? .5 : .5 * fmax(0, (1 - d) / .4)); }
static u32 t_glyph(int x, int y) { static const char *A = ".##..#..##..#####..##..##..#...."; return A[(y & 7) * 4 % 32 + (x & 3)] == '#' ? rgba(1, 1, 1, 1) : 0; }
static void mul(float *o, const float *a, const float *b) { float r[16]; for (int c = 0; c < 4; c++) for (int k = 0; k < 4; k++) { r[4 * c + k] = 0; for (int j = 0; j < 4; j++) r[4 * c + k] += a[4 * j + k] * b[4 * c + j]; } memcpy(o, r, 64); }
static void view(float *o, double ry, double rx, double x, double y, double z)
{
	float P[16] = { 1.8f * H / W, 0, 0, 0, 0, 1.8f, 0, 0, 0, 0, -1.02020202f, -1, 0, 0, -.202020202f, 0 }, A[16] = { cos(ry), 0, -sin(ry), 0, 0, 1, 0, 0, sin(ry), 0, cos(ry), 0, x, y, z, 1 }, B[16] = { 1, 0, 0, 0, 0, cos(rx), sin(rx), 0, 0, -sin(rx), cos(rx), 0, 0, 0, 0, 1 };
	mul(o, P, A); mul(o, o, B);
}
static void cube(void) { for (int f = 0; f < 6; f++) { double c[4][3]; int a = f >> 1; for (int j = 0; j < 4; j++) { double s = f & 1 ? 1 : -1, u = j == 1 || j == 2 ? 1 : -1, v = j > 1 ? 1 : -1; if (f & 1) u = u; else u = -u; c[j][a] = s; c[j][(a + 1) % 3] = u; c[j][(a + 2) % 3] = v; }
	u32 k = rgba(.6 + .4 * (f & 1), .6 + .4 * (f >> 1 & 1), .6 + .4 * (f >> 2 & 1), 1), w = rgba(1, 1, 1, 1); static const int o[6] = { 0, 1, 2, 0, 2, 3 }; for (int j = 0; j < 6; j++) { int i = o[j]; V(c[i][0], c[i][1], c[i][2], i == 1 || i == 2, i > 1, i & 1 ? k : w); } } }

#ifndef ON_LINUX
static struct tg_shader *load(const char *d, const char *n) { char p[400]; static char b[65536]; snprintf(p, sizeof p, "%s/%s.tgsh", d, n); FILE *f = fopen(p, "rb"); if (!f) { printf("no %s\n", p); exit(1); } size_t k = fread(b, 1, sizeof b, f); fclose(f); struct tg_shader *s = tg_shader_load(cx, b, k); if (!s) { printf("%s is refused\n", p); exit(1); } return s; }
#endif

#ifndef ON_LINUX
/* Scenes from 1000 on: some small things onto a picture that is there, once with every tile and once with tg_part(): the same pixels? */
static int parts(struct tg_winsys *ws, int seed, int check)
{
	static uint16_t old[1024 * 1024], all[1024 * 1024]; int rows = (H + 31) & ~31, bad = 0; long full = 0, some = 0; float m[16]; seed_ = seed; view(m, .3, .2, 0, 0, -5);
	int rounds = getenv("TG_ROUNDS") ? atoi(getenv("TG_ROUNDS")) : 40;	/* (the circuit takes seconds for each) */
	for (int round = 0; round < rounds; round++) {
		int first = nc = 0, how = 1 + (round & 1); u32 a, tiles = 0; uint16_t *f = fb.map; nv = 0; (void)first;
		for (int k = 0; k < 1024 * rows; k++) old[k] = k * 40503u >> 3 ^ round * 977;
		for (int pass = 0; pass < 2; pass++) {
			memcpy(f, old, 2048 * rows); tg_part(cx, pass ? how : 0);
			if (!pass) for (int k = 0, n = 1 + (int)rnd(0, 4); k < n; k++) {
				int three = rnd(0, 1) < .3, use = rnd(0, 1) < .5; struct tg_state s = st(three ? m : PIX, use ? tex : col, use ? tex_b : col_b, use ? check : -1); double x = rnd(-60, W), y = rnd(-60, H), w = rnd(1, 200), h = rnd(1, 120); a = nv;
				if (three) for (int j = 0; j < 3; j++) V(rnd(-2, 2), rnd(-2, 2), rnd(-3, round % 8 == 7 ? 6 : 1), rnd(0, 2), rnd(0, 2), rgba(rnd(0, 1), rnd(0, 1), rnd(0, 1), rnd(0, 1)));
				else quad(x, y, x + w, y + h, 0, 0, w / 64, h / 64, rgba(rnd(0, 1), rnd(0, 1), 0, rnd(0, 1)), rgba(0, rnd(0, 1), rnd(0, 1), rnd(0, 1)));
				if (rnd(0, 1) < .5) s.scissor_on = 1, s.scissor[0] = rnd(0, W - 9), s.scissor[1] = rnd(0, H - 9), s.scissor[2] = rnd(1, 300), s.scissor[3] = rnd(1, 200);
				if (rnd(0, 1) < .2) s.viewport[0] = (int)rnd(-90, 90), s.viewport[1] = (int)rnd(-90, 90);
				if (rnd(0, 1) < .5) s.blend = 1, s.src = TG_SRC_ALPHA, s.dst = TG_ONE_MINUS_SRC_ALPHA;
				draw(s, a, -1, 0);
			} else for (int k = 0; k < nc; k++) DIE(tg_draw(cx, &call_[k].s, TG_TRIANGLES, call_[k].at, call_[k].n, 0));
			DIE(tg_flush(cx)); DIE(ws->finish(ws)); if (!pass) memcpy(all, f, 2048 * rows), full += tg_stats(cx)->tiles; else some += tiles = tg_stats(cx)->tiles;
		}
		const int *b = tg_stats(cx)->box; int differ = 0, outside = 0, most = 0;
		for (int y = 0; y < rows; y++) for (int x = 0; x < 1024; x++) { int k = y * 1024 + x; if (y >= H || x >= W) { if (y >= rows || x >= ((W + 63) & ~63)) outside += f[k] != old[k]; continue; }	/* (what is behind the picture in its last tiles is nobody's) */
			differ += f[k] != all[k]; for (int j = 0; j < 3 && f[k] != all[k]; j++) { static const int sh[3] = { 11, 5, 0 }, ma[3] = { 31, 63, 31 }; int e = abs((f[k] >> sh[j] & ma[j]) - (all[k] >> sh[j] & ma[j])) * 63 / ma[j]; most = e > most ? e : most; } outside += f[k] != old[k] && (x < b[0] || x >= b[2] || y < b[1] || y >= b[3]); }
		if (differ || outside) { bad++; printf("  round %d: %d pixels differ (up to %d of 63; %u triangles cut), %d changed outside of the box %d,%d - %d,%d\n", round, differ, most, tg_stats(cx)->clipped, outside, b[0], b[1], b[2], b[3]); }
	}
	printf("PARTS of the picture: %d of %d wrong; %ld tiles instead of %ld\n", bad, rounds, some, full); return bad || tg_sim_stray();
}
#endif
int main(int argc, char **argv)
{
	int sc = argc > 4 ? atoi(argv[4]) : 0; struct tg_winsys *ws = WINSYS(argv); float m[16]; u32 a, white = rgba(1, 1, 1, 1);
	if (argc < 4) return 2;
	cx = tg_create(ws); vert = load(argv[3], "vert"); tex = load(argv[3], "tex"); tex_b = load(argv[3], "tex_b"); tint = load(argv[3], "tint"); tint_b = load(argv[3], "tint_b"); col = load(argv[3], "col"); col_b = load(argv[3], "col_b"); near_ = load(argv[3], "near"); (void)near_;
	DIE(ws->create(ws, 2048 * ((H + 63) & ~63), TINYGPU_BO_SCANOUT, &fb)); DIE(ws->create(ws, 4096 * sizeof(struct v), 0, &vb)); vv = vb.map; tg_target(cx, &fb); if (W != 640 || H != 480) tg_size(cx, W, H); bg[0] = .1f; bg[1] = .2f; bg[2] = .3f; tg_clear(cx, bg[0], bg[1], bg[2]);
	int check = texture(64, 64, t_check, 0), win = texture(128, 96, t_win, 0), sh = texture(32, 32, t_shadow, 0), gl = texture(16, 16, t_glyph, 0), mip = texture(128, 128, t_check, 1);
#ifndef ON_LINUX
	if (sc >= 1000) { DIE(tg_flush(cx)); return parts(ws, sc, check); }
#endif
	if (sc == 0 || sc == 1) {			/* colours: a gradient over the frame; a triangle that goes behind the eye; one cut by the scissor */
		a = nv; quad(0, 0, W, H, 0, 0, 1, 1, rgba(.15, .3, .6, 1), rgba(.5, .3, .5, 1)); draw(st(PIX, col, col_b, -1), a, -1, 0);
		view(m, .3, 0, 0, -1, -2); a = nv; V(-1, 0, -6, 0, 0, rgba(1, .2, .2, 1)); V(3, 0, 4, 0, 0, rgba(.2, 1, .2, 1)); V(3, .3, -6, 0, 0, rgba(.2, .2, 1, 1)); draw(st(m, col, col_b, -1), a, -1, 0);
		a = nv; V(300, -100, 0, 0, 0, white); V(900, 200, 0, 0, 0, rgba(1, .5, 0, 1)); V(420, 180, 0, 0, 0, rgba(0, .5, .5, 1)); struct tg_state s = st(PIX, col, col_b, -1); s.scissor_on = 1; s.scissor[0] = 401; s.scissor[1] = 330; s.scissor[2] = 170; s.scissor[3] = 133; draw(s, a, -1, 0);
	}
	if (sc == 0 || sc == 2) {			/* cubes, depth, culling, two sizes of the same texture with levels */
		struct tg_state s; view(m, .7, .5, -1.3, .9, -6); a = nv; cube(); s = st(m, tex, tex_b, check); s.depth_test = 1; s.cull = TG_CULL_BACK; s.viewport[0] = 0; draw(s, a, check, 1);
		view(m, 2.4, .9, -.6, .3, -6.6); a = nv; cube(); s = st(m, tex, tex_b, check); s.depth_test = 1; draw(s, a, check, 1);
		view(m, .4, .3, 7, 3.6, -16); a = nv; cube(); s = st(m, tex, tex_b, mip); s.depth_test = 1; s.cull = TG_CULL_BACK; draw(s, a, mip, 1);
	}
	if (sc == 0 || sc == 3) {			/* a desktop: shadows, windows, a see-through panel, text */
		static const int w[3][4] = { { 40, 210, 260, 200 }, { 230, 260, 250, 180 }, { 430, 200, 170, 220 } };
		for (int k = 0; k < 3; k++) { struct tg_state s = st(PIX, tint, tint_b, sh); s.blend = 1; s.src = TG_SRC_ALPHA; s.dst = TG_ONE_MINUS_SRC_ALPHA; a = nv; quad(w[k][0] - 14, w[k][1] - 10, w[k][0] + w[k][2] + 14, w[k][1] + w[k][3] + 18, 1 / 64., 1 / 64., 63 / 64., 63 / 64., white, white); draw(s, a, sh, 1);
			a = nv; quad(w[k][0], w[k][1], w[k][0] + w[k][2], w[k][1] + w[k][3], .5 / 128, .5 / 96, 127.5 / 128, 95.5 / 96, white, white); draw(st(PIX, tint, tint_b, win), a, win, 1); }
		struct tg_state s = st(PIX, tint, tint_b, win); s.blend = 1; s.src = TG_SRC_ALPHA; s.dst = TG_ONE_MINUS_SRC_ALPHA; a = nv; quad(0, 0, W, 26, .5, .5, .5, .5, rgba(.1, .1, .1, .6), rgba(.1, .1, .1, .6)); draw(s, a, win, 1);
		s = st(PIX, tint, tint_b, gl); s.blend = 1; s.src = TG_ONE; s.dst = TG_ONE_MINUS_SRC_ALPHA; a = nv; for (int k = 0; k < 40; k++) quad(10 + 9 * k, 6, 18 + 9 * k, 22, 1 / 16. * (k % 4) * 4, 0, 1 / 16. * (k % 4) * 4 + 4 / 16., .5, white, white); draw(s, a, gl, 1);
	}
	if (sc >= 4) {					/* anything at all (the number is the seed): kinds of draw calls, blending, culling, scissor and depth mixed */
		seed_ = sc; int depth = sc & 1; view(m, .3, .2, 0, 0, -5);
		for (int k = 0; k < 7; k++) {
			int mode = (int)rnd(0, 3), n = mode ? 6 : 9, use = rnd(0, 1) < .5; uint16_t ix[9]; u32 at0 = nv; double cx_ = rnd(-1.5, 1.5), cy = rnd(-1, 1), cz = rnd(-2, 1.5); struct tg_state s = st(m, use ? tex : col, use ? tex_b : col_b, use ? check : -1);
			for (int j = 0; j < 9; j++) { double g = j * 1.1; V(cx_ + (mode == 1 ? .5 * j - 1.2 : j ? 1.3 * cos(g) : 0) + rnd(-.2, .2), cy + (mode == 1 ? (j & 1) - .5 : j ? 1.3 * sin(g) : 0) + rnd(-.2, .2), cz + rnd(-.5, .5), rnd(0, 2), rnd(0, 2), rgba(rnd(.2, 1), rnd(.2, 1), rnd(.2, 1), rnd(.2, 1))); }
			for (int j = 0; j < n; j++) ix[j] = at0 + (mode ? j : (int)rnd(0, 9));
			s.depth_test = depth; s.cull = (int)rnd(0, 3); s.front_cw = rnd(0, 1) < .5; if (rnd(0, 1) < .3) s.scissor_on = 1, s.scissor[0] = 150, s.scissor[1] = 90, s.scissor[2] = 301, s.scissor[3] = 283;
			if (!depth && rnd(0, 1) < .4) s.blend = 1, s.src = rnd(0, 1) < .5 ? TG_SRC_ALPHA : TG_ONE, s.dst = rnd(0, 1) < .5 ? TG_ONE_MINUS_SRC_ALPHA : TG_ONE;
			draw_index(s, mode, n, ix, use ? check : -1);
		}
	}
	printf("%d draw calls, %u vertices\n", nc, nv); DIE(tg_flush(cx)); const struct tg_stats *q = tg_stats(cx);
#ifdef ON_LINUX
	DIE(ws->finish(ws)); return over(fb.map, q);
#else
	printf("%u launches, %u triangles drawn (%u of them cut, %u from behind), %u pairs, %u passes (%u go on with the picture; depths lost: %u), %u cycles: %.1f pictures a second at 50 MHz\n", q->launches, q->triangles, q->clipped, q->culled, q->pairs, q->passes, q->kept, q->lost_depth, tg_sim_cycles(), 5e7 / tg_sim_cycles());
	ref(); const uint16_t *f = fb.map; char p[400]; snprintf(p, sizeof p, "%s/gpu.ppm", argv[1]); FILE *g = fopen(p, "wb"); snprintf(p, sizeof p, "%s/ref.ppm", argv[1]); FILE *h = fopen(p, "wb"); fprintf(g, "P6 %d %d 255\n", W, H); fprintf(h, "P6 %d %d 255\n", W, H); long far[4] = { 0 }, sum = 0, em = 0, off[8] = { 0 }; int shown = 0;
	for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { u32 c = f[y * 1024 + x]; int v[3] = { (c >> 11) * 255 / 31, (c >> 5 & 63) * 255 / 63, (c & 31) * 255 / 31 }, d = 0; for (int k = 0; k < 3; k++) { int r = (int)(pic[y][x][k] * 255 + .5), e = abs(r - v[k]); d = e > d ? e : d; fputc(v[k], g); fputc(r, h); }
		if (edge[y][x]) { em++; continue; } sum++; far[0] += d > 6; far[1] += d > 10; far[2] += d > 20; far[3] += d > 60; if (d > 20 && shown++ < 5) printf("  %d, %d: %d %d %d, right %.0f %.0f %.0f\n", x, y, v[0], v[1], v[2], pic[y][x][0] * 255, pic[y][x][1] * 255, pic[y][x][2] * 255); }
	fclose(g); fclose(h); (void)off;
	printf("CHECK of %ld pixels (%ld at edges left out): more than 6 of 255 off: %ld, 10: %ld, 20: %ld, 60: %ld\n", sum, em, far[0], far[1], far[2], far[3]); return far[2] > 0 || tg_sim_stray();
#endif
}
