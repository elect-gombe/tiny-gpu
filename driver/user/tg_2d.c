// SPDX-License-Identifier: MIT
/* see tg_2d.h */
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include "../common/tg_waits.h"
#include "tg_2d.h"

#define ROUND(x, n) (((x) + (n) - 1) / (n) * (n))
enum { RING = 3, BIG = 1024 * 320 };	/* BIG: pixels of a polygon; circuits without the fix d8f9a01 in tri_setup.sv lose corners somewhere above 1024 x 500; it costs nothing to draw such ones in parts */
/* a polygon's numbers */
enum { N_DEPTH, N_KIND, N_BASE, N_PITCH, N_SHIFT, N_COLOUR, N_U, N_UX, N_UY, N_V, N_VX, N_VY };	/* SHIFT: with texel on pixel what comes to the address; else alpha */
enum { K_OTHER = 1, K_FILL = 2, K_SAME565 = 4, K_COLOUR = 8, K_565 = 16, K_OPAQUE = 32, K_ALPHA = 64, K_RGBA = 128 };	/* 0: 32 bits a pixel, texel on pixel, nothing below is seen */

#ifndef DMA_LEAST
#define DMA_LEAST (128 * 128)		/* pixels of a rectangle that the DMA takes: for a smaller one the interrupt between it and the passes costs more than the GPU's threads do */
#endif
struct rect { struct tg_2d_rect r; struct tg_2d_src src; int pass, dma, lot; };		/* dma: copied or filled without threads, before the pass of this number; lot: which of several boxes of tiles of this pass */
enum { LUMP = 16 }; struct lump { struct tg_2d_rect r; int top; };		/* so many rectangles in a row: a box around them, the last pass */
struct tg_2d { int copy; struct tg_winsys *ws; struct tg_bo scrap, prog, ring[RING]; unsigned long long job[RING]; int at, used; struct rect *r; u32 n, m; struct tg_2d_stats st; };

/* ---- the program */
enum { ADD, SUB, AND, OR, XOR, SHL, SHR, MUL, MULHU, CEQ, CLT, CLTU, CMOV, MOV, FEQ, FLT_, FLE, LD, ST, LDK, BNZ, BZ, JOIN };
struct as { u32 w[2 * 256]; int n, lab[16]; struct { int at, op, s, l, j; } fix[32]; int nf; };
static void word(struct as *a, u32 lo, u32 hi) { a->w[2 * a->n] = lo; a->w[2 * a->n++ + 1] = hi; }
static void rr(struct as *a, int op, int d, int s, int t) { word(a, 6u << 28 | (u32)d << 23 | s << 18 | t << 13 | op << 7, 0); }
static void ri(struct as *a, int op, int d, int s, u32 n) { word(a, 6u << 28 | (u32)d << 23 | s << 18 | 1 << 12 | op << 7, n); }
static void num(struct as *a, int d, int k) { ri(a, LDK, d, 0, k); }
static void go(struct as *a, int op, int s, int l, int j) { a->fix[a->nf].at = a->n; a->fix[a->nf].op = op; a->fix[a->nf].s = s; a->fix[a->nf].l = l; a->fix[a->nf++].j = j; word(a, 0, 0); }	/* threads with bit 0 of s (BZ: without) go to l; all meet at j */
static void to(struct as *a, int l) { go(a, -1, 0, l, 0); }
static void here(struct as *a, int l) { a->lab[l] = a->n; }
static void meet(struct as *a, int l) { here(a, l); ri(a, JOIN, 0, 0, 0); }

/* px: with the instructions for a pixel's 4 bytes at once. What is laid over something has to have its alpha multiplied in, or the colours run over; and a step (of 31 or 63) more or less than the long way, now and then */
static void px4(struct as *a, int op, int more, int d, int s, int t) { word(a, 0xEu << 28 | (u32)d << 23 | s << 18 | t << 13 | 1 << 12 | 1 << 10, op << 3 | more); }
enum { SETF = 1, LERP8, PK565, UP565, NONE = 64, SWAP = 64, BYTE = 4 };
static int program(u32 *out, int rgba, int px)
{
	enum { X = 2, Y = 3, KIND = 4, C = 5, T = 6, OUT = 7, U = 8, V = 9, W = 10, D = 11, IA = 12, Z = 13 };
	enum { OTHER, END, PLAIN, FILL, SAME, COLOUR, TEXEL, WIDE, HAVE, SOLID, FULL, BGRA }; struct as a = { .n = 0 };

	num(&a, KIND, N_KIND);
	num(&a, C, N_PITCH); rr(&a, MUL, C, C, Y); ri(&a, SHL, T, X, 1); rr(&a, ADD, C, C, T); num(&a, T, N_BASE); rr(&a, ADD, C, C, T); num(&a, T, N_SHIFT); rr(&a, ADD, C, C, T);
	go(&a, BNZ, KIND, OTHER, END);

	/* 8 bits a channel to 5, 6, 5, to the nearest: (x * 31 + 127) / 255 = (x * 249 + 1014) >> 11, (x * 63 + 127) / 255 = (x * 253 + 505) >> 10; blue and red side by side */
	ri(&a, LD, C, C, 0);
	if (px) {
		px4(&a, PK565, rgba ? SWAP : 0, OUT, C, 0); to(&a, END);
	} else {
		ri(&a, AND, T, C, 0x00FF00FF); ri(&a, MUL, T, T, 249); ri(&a, ADD, T, T, 0x03F603F6); 
		if (rgba) {
			ri(&a, SHR, OUT, T, 27); ri(&a, AND, T, T, 0xF800);
		} else {
			ri(&a, SHR, OUT, T, 11); ri(&a, AND, OUT, OUT, 31); ri(&a, SHR, T, T, 16); ri(&a, AND, T, T, 0xF800);
		}
		rr(&a, OR, OUT, OUT, T);
		ri(&a, SHR, T, C, 8); ri(&a, AND, T, T, 255); ri(&a, MUL, T, T, 253); ri(&a, ADD, T, T, 505); ri(&a, SHR, T, T, 5); ri(&a, AND, T, T, 0x7E0); rr(&a, OR, OUT, OUT, T);
		to(&a, END);
	}
	here(&a, OTHER);
	ri(&a, SHR, T, KIND, 1); go(&a, BNZ, T, FILL, END);
	ri(&a, SHR, T, KIND, 2); go(&a, BNZ, T, SAME, END);

	/* any texel, with alpha, over what is there */
	ri(&a, SHR, T, KIND, 3); go(&a, BNZ, T, COLOUR, HAVE);
	num(&a, U, N_UX); rr(&a, MUL, U, U, X); num(&a, T, N_UY); rr(&a, MUL, T, T, Y); rr(&a, ADD, U, U, T); num(&a, T, N_U); rr(&a, ADD, U, U, T); ri(&a, SHR, U, U, 16); ri(&a, MOV, Z, 0, 0); word(&a, 0xB00 | U << 23 | U << 18 | Z << 13, 0);
	num(&a, V, N_VX); rr(&a, MUL, V, V, X); num(&a, T, N_VY); rr(&a, MUL, T, T, Y); rr(&a, ADD, V, V, T); num(&a, T, N_V); rr(&a, ADD, V, V, T); ri(&a, SHR, V, V, 16); word(&a, 0xB00 | V << 23 | V << 18 | Z << 13, 0);		/* (MAX16 with 0: a pixel beside the rectangle, which is not drawn, may be before the picture) */
	num(&a, T, N_PITCH); rr(&a, MUL, V, V, T); num(&a, T, N_BASE); rr(&a, ADD, V, V, T); rr(&a, ADD, V, V, U);
	ri(&a, SHR, T, KIND, 4); go(&a, BZ, T, WIDE, TEXEL);
	ri(&a, AND, T, V, ~1u); ri(&a, LD, C, T, 0); ri(&a, AND, T, V, 1); ri(&a, SHL, T, T, 4); rr(&a, SHR, C, C, T);		/* RGB565: 5 bits to 8: (x * 527 + 23) >> 6, 6 bits: (x * 259 + 33) >> 6 */
	if (px) {
		px4(&a, UP565, 0, C, C, 0); to(&a, TEXEL);
	} else {
		ri(&a, AND, T, C, 31); ri(&a, MUL, T, T, 527); ri(&a, ADD, T, T, 23); ri(&a, SHR, W, T, 6);
		ri(&a, SHR, T, C, 5); ri(&a, AND, T, T, 63); ri(&a, MUL, T, T, 259); ri(&a, ADD, T, T, 33); ri(&a, SHR, T, T, 6); ri(&a, SHL, T, T, 8); rr(&a, OR, W, W, T);
		ri(&a, SHR, T, C, 11); ri(&a, AND, T, T, 31); ri(&a, MUL, T, T, 527); ri(&a, ADD, T, T, 23); ri(&a, SHR, T, T, 6); ri(&a, SHL, T, T, 16); rr(&a, OR, C, W, T);
		to(&a, TEXEL);
	}
	here(&a, WIDE); rr(&a, ADD, V, V, U); ri(&a, LD, C, V, 0);
	meet(&a, TEXEL);
	ri(&a, SHR, T, KIND, 7); go(&a, BZ, T, BGRA, BGRA); ri(&a, SHR, T, C, 16); ri(&a, SHL, W, C, 16); rr(&a, OR, T, T, W); ri(&a, AND, T, T, 0x00FF00FF); ri(&a, AND, C, C, 0xFF00FF00); rr(&a, OR, C, C, T); meet(&a, BGRA);
	to(&a, HAVE);
	here(&a, COLOUR); num(&a, C, N_COLOUR);
	meet(&a, HAVE);
	ri(&a, SHR, T, KIND, 5); go(&a, BZ, T, SOLID, SOLID); ri(&a, OR, C, C, 0xFF000000); meet(&a, SOLID);
	ri(&a, SHR, T, KIND, 6); go(&a, BZ, T, FULL, FULL);			/* all four channels times alpha / 255 */
	num(&a, T, N_SHIFT);
	if (px) {
		px4(&a, SETF, BYTE, 31, T, 0); ri(&a, MOV, U, 0, 0); px4(&a, LERP8, 0, C, U, C);
	} else {
		ri(&a, AND, U, C, 0x00FF00FF); rr(&a, MUL, U, U, T); ri(&a, ADD, U, U, 0x00800080); ri(&a, SHR, V, U, 8); ri(&a, AND, V, V, 0x00FF00FF); rr(&a, ADD, U, U, V); ri(&a, SHR, U, U, 8); ri(&a, AND, U, U, 0x00FF00FF);
		ri(&a, SHR, W, C, 8); ri(&a, AND, W, W, 0x00FF00FF); rr(&a, MUL, W, W, T); ri(&a, ADD, W, W, 0x00800080); ri(&a, SHR, V, W, 8); ri(&a, AND, V, V, 0x00FF00FF); rr(&a, ADD, W, W, V); ri(&a, AND, W, W, 0xFF00FF00); rr(&a, OR, C, U, W);
	}
	meet(&a, FULL);
	num(&a, V, 16); ri(&a, SHL, T, Y, 10); rr(&a, ADD, V, V, T); rr(&a, ADD, V, V, X); ri(&a, AND, T, V, ~1u); ri(&a, LD, D, T, 0); ri(&a, AND, T, X, 1); ri(&a, SHL, T, T, 4); rr(&a, SHR, D, D, T);
	if (px) {
		px4(&a, UP565, 0, D, D, 0); px4(&a, SETF, BYTE | 3, 31, C, 0); px4(&a, LERP8, NONE, D, D, 0); rr(&a, ADD, D, D, C); px4(&a, PK565, 0, OUT, D, 0); to(&a, END);
	} else {
		ri(&a, SHR, IA, C, 24); ri(&a, XOR, IA, IA, 255); ri(&a, MOV, OUT, 0, 0);
		for (int k = 0; k < 3; k++) {						/* (new * top + old * (255 - alpha)) / 255, to the nearest */
			static const int from[3] = { 0, 8, 16 }, at[3] = { 0, 5, 11 }, top[3] = { 31, 63, 31 };

			ri(&a, SHR, U, C, from[k]); ri(&a, AND, U, U, 255); ri(&a, MUL, U, U, top[k]); ri(&a, SHR, V, D, at[k]); ri(&a, AND, V, V, top[k]); rr(&a, MUL, V, V, IA); rr(&a, ADD, U, U, V);
			ri(&a, ADD, U, U, 128); ri(&a, SHR, V, U, 8); rr(&a, ADD, U, U, V); ri(&a, SHR, U, U, 8); ri(&a, MOV, T, 0, top[k]); word(&a, 0xA00 | U << 23 | U << 18 | T << 13, 0);
			ri(&a, SHL, U, U, at[k]); rr(&a, OR, OUT, OUT, U);
		}
		to(&a, END);
	}
	here(&a, SAME); rr(&a, SUB, C, C, X); ri(&a, AND, T, C, ~1u); ri(&a, LD, T, T, 0); ri(&a, AND, C, C, 1); ri(&a, SHL, C, C, 4); rr(&a, SHR, OUT, T, C); ri(&a, AND, OUT, OUT, 0xFFFF); to(&a, END);
	here(&a, FILL); num(&a, OUT, N_COLOUR);
	meet(&a, END);
	num(&a, Z, N_DEPTH); word(&a, 0x1210 | OUT << 18 | Z << 13, 0);
	for (int k = 0; k < a.nf; k++) {
		int at = a.fix[k].at, l = a.lab[a.fix[k].l], j = a.lab[a.fix[k].j];

		if (a.fix[k].op < 0) {
			a.w[2 * at] = 0x1E000000u | (l >> 8) << 12 | (l & 255); continue;
		}
		a.w[2 * at] = 6u << 28 | a.fix[k].s << 18 | 1 << 12 | a.fix[k].op << 7; a.w[2 * at + 1] = l | (l == j) << 10 | j << 16 | (at + 1 == j) << 26;
	}
	if (!getenv("TINYGPU_WAIT_ALL"))
		tg_waits(a.w, a.n, false);
	memcpy(out, a.w, 8 * a.n); return a.n;
}

struct tg_2d *tg_2d_create(struct tg_winsys *ws)
{
	struct tg_2d *g = calloc(1, sizeof *g);

	if (g && ws->create(ws, 8192, TINYGPU_BO_PROGRAM, &g->prog)) {
		free(g); return 0;
	}
	if (g) {
		const char *s = getenv("TINYGPU_COPY"); g->ws = ws; g->copy = ws->more & TG_MORE_COPY && !(s && !atoi(s)); program(g->prog.map, 0, ws->more & TG_MORE_PIXELS); program((u32 *)g->prog.map + 1024, 1, ws->more & TG_MORE_PIXELS);
		if (ws->create(ws, 2048 * 32, 0, &g->scrap)) {
			ws->destroy(ws, &g->prog); free(g); return 0;
		}
	}
	return g;
}
void tg_2d_destroy(struct tg_2d *g)
{
	g->ws->finish(g->ws);
	for (int k = RING; k--;)
		if (g->ring[k].handle)
			g->ws->destroy(g->ws, g->ring + k);
	g->ws->destroy(g->ws, &g->scrap); g->ws->destroy(g->ws, &g->prog); free(g->r); free(g);
}
const struct tg_2d_stats *tg_2d_stats(const struct tg_2d *g) { return &g->st; }

void tg_2d_drop(struct tg_2d *g) { g->n = 0; }

int tg_2d_add(struct tg_2d *g, const struct tg_2d_rect *in)
{
	struct tg_2d_rect c = *in; const struct tg_2d_rect *r = &c;

	c.x0 = c.x0 > 0 ? c.x0 : 0; c.y0 = c.y0 > 0 ? c.y0 : 0; c.x1 = c.x1 < 1024 ? c.x1 : 1024; c.y1 = c.y1 < 1024 ? c.y1 : 1024;
	if (r->x0 >= r->x1 || r->y0 >= r->y1)
		return 0;
	if ((c.x1 - c.x0) * (c.y1 - c.y0) > BIG) {
		int e;

		c.y1 = c.y0 + 320;
		if ((e = tg_2d_add(g, &c)))
			return e;
		c.y0 = c.y1; c.y1 = in->y1; return tg_2d_add(g, &c);
	}
	if (g->n == g->m) {
		void *p = realloc(g->r, sizeof *g->r * (2 * g->m + 32));

		if (!p)
			return -ENOMEM;
		g->r = p; g->m = 2 * g->m + 32;
	}
	g->r[g->n] = (struct rect){ .r = *r };
	if (r->src)
		g->r[g->n].src = *r->src;
	g->n++; return 0;
}

/* ---- a job */
struct job { u32 *cmd; u32 nc; struct drm_tinygpu_reloc *rel, *rel2; u32 nr, nr2, h[1024]; u32 nb; };
static int bo(struct job *j, const struct tg_bo *b)
{
	for (u32 k = 0; k < j->nb; k++)
		if (j->h[k] == b->handle)
			return k;
	if (j->nb == 1024)
		return -1;
	j->h[j->nb] = b->handle; return j->nb++;
}

/* ---- the DMA: what is one colour or a texel for each pixel in the frame's own format, and lies over nothing that a pass draws */
static int cross(const struct tg_2d_rect *a, const struct tg_2d_rect *b) { return a->x0 < b->x1 && b->x0 < a->x1 && a->y0 < b->y1 && b->y0 < a->y1; }
static long inner(const struct tg_2d_rect *a, const struct tg_2d_rect *b)
{
	const int x0 = a->x0 > b->x0 ? a->x0 : b->x0, x1 = a->x1 < b->x1 ? a->x1 : b->x1, y0 = a->y0 > b->y0 ? a->y0 : b->y0, y1 = a->y1 < b->y1 ? a->y1 : b->y1; return x0 < x1 && y0 < y1 ? (long)(x1 - x0) * (y1 - y0) : 0;
}
static u32 to565(u32 o) { return ((o & 255) * 249 + 1014) >> 11 | (((o >> 8 & 255) * 253 + 505) >> 10) << 5 | (((o >> 16 & 255) * 249 + 1014) >> 11) << 11; }
/* the first texel's place; -1: not for the DMA (it may not leave the buffer: the driver would refuse the whole job) */
static long long texels(const struct rect *q, const struct tg_bo *frame)
{
	const struct tg_2d_rect *r = &q->r; const struct tg_2d_src *s = &q->src; const long long x = (r->u0 + (u32)r->x0 * 65536) >> 16, y = (r->v0 + (u32)r->y0 * 65536) >> 16, at = s->at + y * s->pitch + 2 * x;

	if (!s->rgb565 || r->ux != 65536 || r->uy || r->vx || r->vy != 65536 || s->bo->handle == frame->handle || (s->at | s->pitch) & 1 || s->pitch > 65535 || x + (r->x1 - r->x0) > 65536 || y + (r->y1 - r->y0) > 65536)
		return -1;
	return at + (long long)(r->y1 - r->y0 - 1) * s->pitch + 2 * (r->x1 - r->x0) <= s->bo->size ? at : -1;
}
static int by_dma(const struct tg_2d *g, u32 k, u32 n, const struct tg_bo *frame)	/* (0 .. k - 1 are decided already; k + 1 .. n - 1 lie on top of it) */
{
	const struct tg_2d_rect *r = &g->r[k].r; const long area = (long)(r->x1 - r->x0) * (r->y1 - r->y0); long gone = 0;

	if (!g->copy || r->blend || area < DMA_LEAST || (r->src ? texels(g->r + k, frame) < 0 : (r->x0 | r->x1) & 1) || 2048u * (r->y1 - 1) + 2 * r->x1 > frame->size)
		return 0;
	for (u32 i = 0; i < k; i++)
		if (!g->r[i].dma && cross(&g->r[i].r, r))
			return 0;
	for (u32 i = k + 1; i < n; i++)			/* what is hidden the GPU leaves out, the DMA does not */
		gone += g->r[i].r.blend ? 0 : inner(&g->r[i].r, r);
	return 2 * gone < area;
}
static void tiles_of(const struct tg_2d_rect *r, int *b) { b[0] = r->x0 & ~63; b[1] = r->y0 & ~31; b[2] = ROUND(r->x1, 64); b[3] = ROUND(r->y1, 32); }
/* A pass draws all tiles between its rectangles. Where the DMA has done the middle (a window's border around a page) that would be the most of it: so several passes, one after the other: rectangles
 * that lie on each other stay in one of them, and what costs few tiles more together does too -> how many */
static int lots(struct tg_2d *g, u32 n, int p)
{
	int b[24][4], of[24], c = 0; u32 id[24];

	for (u32 k = 0; k < n; k++) {
		if (g->r[k].dma || g->r[k].pass != p)
			continue;
		if (c == 24) {
			for (k = 0; k < n; k++)
				g->r[k].lot = 0;
			return 1;
		}
		tiles_of(&g->r[k].r, b[c]); of[c] = c; id[c++] = k;
	}
	for (int again = 2; again;) {					/* first those that have to, then those that may as well */
		const int must = again == 2; again = 0;
		for (int i = 0; i < c; i++)
			for (int j = 0; j < i && of[i] == i; j++) {
				if (of[j] != j)
					continue;
				int u[4] = { b[i][0] < b[j][0] ? b[i][0] : b[j][0], b[i][1] < b[j][1] ? b[i][1] : b[j][1], b[i][2] > b[j][2] ? b[i][2] : b[j][2], b[i][3] > b[j][3] ? b[i][3] : b[j][3] };
				const long a = (long)(b[i][2] - b[i][0]) * (b[i][3] - b[i][1]) + (long)(b[j][2] - b[j][0]) * (b[j][3] - b[j][1]); int on = 0;

				for (int m = 0; m < c * c && must && !on; m++)
					on = of[m / c] == i && of[m % c] == j && cross(&g->r[id[m / c]].r, &g->r[id[m % c]].r);
				if (must ? !on : (long)(u[2] - u[0]) * (u[3] - u[1]) > a + 8 * 2048)
					continue;
				for (int m = 0; m < c; m++)
					of[m] = of[m] == i ? j : of[m];
				memcpy(b[j], u, sizeof u); again = must ? 2 : 1;
			}
		if (must && !again)
			again = 1;
	}
	int m = 0;
	for (int i = 0; i < c; i++) {					/* numbers without gaps */
		if (of[i] == i) {
			for (int j = 0; j < c; j++)
				if (of[j] == i)
					g->r[id[j]].lot = m;
			m++;
		}
	}
	return m;
}

int tg_2d_flush(struct tg_2d *g, const struct tg_bo *frame, int w, int h)
{
	u32 n = 0, nd = 0, bytes = 0; int np = 0, e = 0; struct tg_bo *t; struct job j = { 0 }; const int fw = ROUND(w, 64), fh = ROUND(h, 32);

	memset(&g->st, 0, sizeof g->st);
	for (u32 k = 0; k < g->n; k++) {				/* what is seen; and its pass: not before anything below it, and see-through after it */
		struct rect q = g->r[k];

		q.r.x0 = q.r.x0 > 0 ? q.r.x0 : 0; q.r.y0 = q.r.y0 > 0 ? q.r.y0 : 0; q.r.x1 = q.r.x1 < w ? q.r.x1 : w; q.r.y1 = q.r.y1 < h ? q.r.y1 : h; q.pass = q.dma = q.lot = 0;
		if (q.r.x0 >= q.r.x1 || q.r.y0 >= q.r.y1)
			continue;
		g->r[n++] = q;
	}
	struct lump *lu = malloc(sizeof *lu * (n / LUMP + 1));		/* (a line of text is many rectangles: not each against each) */
	if (!lu)
		return -ENOMEM;
	for (u32 k = 0; k < n; k++) {
		struct rect *q = g->r + k; struct lump *l = lu + k / LUMP;

		q->dma = by_dma(g, k, n, frame); nd += q->dma;
		for (u32 m = 0; m * LUMP < k; m++)
			for (u32 i = m * LUMP; i < k && i < (m + 1) * LUMP && lu[m].top + 1 > q->pass && cross(&lu[m].r, &q->r); i++) {	/* (over a copy: it is done before the pass; a copy over a copy: after it) */
				int p = g->r[i].pass + (q->dma || (q->r.blend && !g->r[i].dma));

				if (p > q->pass && cross(&g->r[i].r, &q->r))
					q->pass = p;
			}
		if (k % LUMP == 0)
			l->r = q->r, l->top = q->pass;
		l->r.x0 = q->r.x0 < l->r.x0 ? q->r.x0 : l->r.x0; l->r.y0 = q->r.y0 < l->r.y0 ? q->r.y0 : l->r.y0; l->r.x1 = q->r.x1 > l->r.x1 ? q->r.x1 : l->r.x1; l->r.y1 = q->r.y1 > l->r.y1 ? q->r.y1 : l->r.y1; l->top = q->pass > l->top ? q->pass : l->top;
		np = q->pass + 1 > np ? q->pass + 1 : np;
	}
	g->n = 0;
	int nl = 0, *lot = n ? calloc(np + 1, sizeof *lot) : 0;			/* lot[p]: the boxes of pass p, in all nl; without the DMA one each */
	if (!lot) {
		free(lu); return n ? -ENOMEM : 0;
	}
	for (int p = 0; p < np; p++)
		nl += lot[p] = nd ? lots(g, n, p) : 1;
	for (int p = 0, l = 0; p < np; l + 1 < lot[p] ? l++ : (p++, l = 0)) {
		u32 c = 4;

		if (!lot[p])
			continue;
		for (u32 k = 0; k < n; k++)
			c += g->r[k].pass == p && !g->r[k].dma && g->r[k].lot == l;
		if (c > 8000) {
			free(lot); free(lu); return -E2BIG;
		}
		bytes += ROUND(128 * c + ROUND(4 * c, 256), 256);
	}
	const u32 cat = bytes; bytes += 512;
	t = g->ring + g->at;
	if (nl)
		g->at = (g->at + 1) % RING;
	if (!nl) {							/* nothing but copies: no records */
	} else if (g->ws->finish_to) {
		g->ws->finish_to(g->ws, g->job[t - g->ring]);		/* (the job that had these records; one that failed does not have them any more either) */
	} else if (++g->used >= RING) {					/* (all jobs before are done after this: the next ones have the ring for themselves) */
		g->ws->finish(g->ws); g->used = 0;
	}
	if (nl && t->size < bytes) {
		if (t->handle)
			g->ws->destroy(g->ws, t);
		*t = (struct tg_bo){ 0 };
		if ((e = g->ws->create(g->ws, bytes * 2, 0, t))) {
			*t = (struct tg_bo){ 0 }; free(lot); free(lu); return e;
		}
	}
	j.cmd = malloc(4 * (TINYGPU_P_WORDS * (nl + 1) + TINYGPU_C_WORDS * nd)); j.rel = malloc(sizeof *j.rel * (5 * nl + 5 + 2 * nd + 2 * (n + 4 * nl))); j.rel2 = malloc(sizeof *j.rel2 * 2 * (n + 4 * nl) + 1);
	if (!j.cmd || !j.rel || !j.rel2) {
		e = -ENOMEM; goto out;
	}
	int bp = nl ? bo(&j, &g->prog) : 0, bf = bo(&j, frame), bt = nl ? bo(&j, t) : 0; u32 at = 0;
	if (nl) {	/* first a whole tile beside the picture: every lane of every thread gets a pixel, and with it new registers. Without it a program that branches can hang the GPU after somebody else's job
		 * (board, 2026-12-31, circuits one16o and one16q: 11 of 1108 pictures beside "waves", 0 of 1107 with it): lanes without a pixel still have what that job left */
		u32 *cmd = j.cmd, *q = (u32 *)((char *)t->map + cat), v[12] = { 0 }; const int z = 65000 - 8, bs = bo(&j, &g->scrap); memset(q, 0, 256); v[N_DEPTH] = z - 32768; v[N_KIND] = K_OTHER | K_FILL;
		for (int d = 0; d < 12; d++) q[d] = q[d == 11 ? 29 : 17 + d] = v[d];
		q[12] = (z - 2 - 32768) & 0xffff; q[13] = 0; q[14] = 1024; q[15] = 1024 | 512 << 16; q[16] = 512 << 16;
		for (int k = 0; k < 64; k++) q[64 + k] = 0x80007FFF;
		q[64] = (u32)((512 - 8) & 0xfc00) << 16 | (u32)((1024 - 8) & 0xfc00) << 10;
		memset(cmd, 0, 4 * TINYGPU_P_WORDS); cmd[0] = TINYGPU_CMD_PASS | TINYGPU_P_WORDS << 16; cmd[TINYGPU_P_FLAGS] = TINYGPU_PASS_PIXEL_Y; cmd[TINYGPU_P_PAIRS] = 1; cmd[TINYGPU_P_TEXSIZE] = 0x66; cmd[TINYGPU_P_SIZE] = 64 | 32 << 16;
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ TINYGPU_P_PROG, TINYGPU_RELOC_CMDS, bp, 0, TINYGPU_RELOC_WORD };
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ TINYGPU_P_FB, TINYGPU_RELOC_CMDS, bs, 0, TINYGPU_RELOC_WORD };
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ TINYGPU_P_RECORDS, TINYGPU_RELOC_CMDS, bt, cat, TINYGPU_RELOC_WORD };
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ TINYGPU_P_YTABLE, TINYGPU_RELOC_CMDS, bt, cat + 256, TINYGPU_RELOC_WORD };
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ TINYGPU_P_CONST, TINYGPU_RELOC_CMDS, bs, 0, TINYGPU_RELOC_HALF };
		j.nc += TINYGPU_P_WORDS;
	}

	/* two programs: the short way is for one order of the bytes; the other order takes the long way: so the one with more pixels */
	long order = 0; for (u32 k = 0; k < n; k++) if (g->r[k].r.src && !g->r[k].src.rgb565 && !g->r[k].dma) order += (long)(g->r[k].r.x1 - g->r[k].r.x0) * (g->r[k].r.y1 - g->r[k].r.y0) * (g->r[k].src.rgba ? 1 : -1);
	const int rgba = order > 0;

	for (int p = 0, l = 0; p < np; l + 1 < lot[p] ? l++ : (p++, l = 0)) {
		if (nd && !l)
			for (u32 k = 0; k < n; k++) {			/* what the DMA does before this pass */
				const struct tg_2d_rect *r = &g->r[k].r; u32 *c = j.cmd + j.nc;

				if (!g->r[k].dma || g->r[k].pass != p)
					continue;
				memset(c, 0, 4 * TINYGPU_C_WORDS); c[0] = TINYGPU_CMD_COPY | TINYGPU_C_WORDS << 16; c[TINYGPU_C_FLAGS] = r->src ? TINYGPU_COPY_COPY : TINYGPU_COPY_FILL;
				c[TINYGPU_C_ROW] = 2 * (r->x1 - r->x0); c[TINYGPU_C_ROWS] = r->y1 - r->y0; c[TINYGPU_C_DST_PITCH] = 2048;
				j.rel[j.nr++] = (struct drm_tinygpu_reloc){ j.nc + TINYGPU_C_DST, TINYGPU_RELOC_CMDS, bf, 2048 * r->y0 + 2 * r->x0, TINYGPU_RELOC_PLACE };
				if (r->src) {
					int d = bo(&j, g->r[k].src.bo);

					if (d < 0) {
						e = -E2BIG; goto out;
					}
					c[TINYGPU_C_SRC_PITCH] = g->r[k].src.pitch; j.rel[j.nr++] = (struct drm_tinygpu_reloc){ j.nc + TINYGPU_C_SRC, TINYGPU_RELOC_CMDS, d, (u32)texels(g->r + k, frame), TINYGPU_RELOC_PLACE };
				} else {
					c[TINYGPU_C_SECOND] = to565(r->colour) * 0x10001;
				}
				j.nc += TINYGPU_C_WORDS; g->st.copies++; g->st.copied += (r->x1 - r->x0) * (r->y1 - r->y0); g->st.rects++;
			}
		if (!lot[p])
			continue;
		int b[4] = { fw, fh, 0, 0 }, over = 0; u32 area = 0, c = 0, i = 0, ra = at, ya, *y, *cmd = j.cmd + j.nc;

		for (u32 k = 0; k < n; k++) {
			const struct tg_2d_rect *r = &g->r[k].r;

			if (g->r[k].pass != p || g->r[k].dma || g->r[k].lot != l)
				continue;
			for (u32 m = 0; m * LUMP < k && !over; m++)
				for (u32 i = m * LUMP; i < k && i < (m + 1) * LUMP && !over && cross(&lu[m].r, r); i++)
					over = g->r[i].pass == p && !g->r[i].dma && cross(&g->r[i].r, r);
			b[0] = r->x0 < b[0] ? r->x0 : b[0]; b[1] = r->y0 < b[1] ? r->y0 : b[1]; b[2] = r->x1 > b[2] ? r->x1 : b[2]; b[3] = r->y1 > b[3] ? r->y1 : b[3];
			area += (u32)(r->x1 - r->x0) * (r->y1 - r->y0); c++;
		}
		b[0] &= ~63; b[1] &= ~31; b[2] = ROUND(b[2], 64) - b[0]; b[3] = ROUND(b[3], 32) - b[1];
		const int part = b[2] * b[3] > BIG ? 320 : b[3], keep = over || area != (u32)b[2] * b[3] ? (b[3] + part - 1) / part : 0;		/* pixels of these tiles that nobody writes: last of all a polygon (or some) that copies the frame onto itself */
		c += keep; ya = at + 128 * c; at = ROUND(ya + ROUND(4 * c, 256), 256); y = (u32 *)((char *)t->map + ya);
		for (u32 k = 0; k < (at - ya) / 4; k++)
			y[k] = 0x80007FFF;
		for (u32 k = 0; k < n + keep; k++) {
			struct tg_2d_src own = { frame, 0, 2048, 1, 1 }; struct tg_2d_rect all = { .x0 = b[0], .y0 = b[1] + part * (int)(k - n), .x1 = b[0] + b[2], .alpha = 255, .src = &own, .ux = 65536, .vy = 65536 };
			all.y1 = all.y0 + part < b[1] + b[3] ? all.y0 + part : b[1] + b[3];
			const struct tg_2d_rect *r = k < n ? &g->r[k].r : &all; const struct tg_2d_src *s = k < n ? (r->src ? &g->r[k].src : 0) : &own; u32 v[12] = { 0 }, *q = (u32 *)((char *)t->map + ra + 128 * i), rec[32] = { 0 }; const struct tg_bo *a = 0; u32 delta = 0;
			const int z = k < n ? 65000 - 8 * ((int)i + 1) : 65530, x0 = 16 * (r->x0 - b[0]), x1 = 16 * (r->x1 - b[0]), y0 = 16 * (r->y0 - b[1]), y1 = 16 * (r->y1 - b[1]);

			if (k < n && (g->r[k].pass != p || g->r[k].dma || g->r[k].lot != l))
				continue;
			v[N_DEPTH] = z - 32768;
			if (!s && !r->blend) {
				v[N_KIND] = K_OTHER | K_FILL; v[N_COLOUR] = to565(r->colour);
			} else if (!s) {
				v[N_KIND] = K_OTHER | K_COLOUR; v[N_COLOUR] = r->colour;
			} else {
				a = s->bo; delta = s->at & ~3u; v[N_PITCH] = s->pitch / 2;
				if (!r->blend && (s->rgb565 || !s->rgba == !rgba) && r->ux == 65536 && !r->uy && !r->vx && r->vy == 65536) {	/* texel on pixel */
					int32_t u = (int32_t)r->u0 >> 16, w_ = (int32_t)r->v0 >> 16; int one = s->rgb565 ? 1 : 2;

					v[N_KIND] = s->rgb565 ? K_OTHER | K_SAME565 : 0; v[N_SHIFT] = (u32)(w_ + b[1]) * (s->pitch / 2) + (u32)((u + b[0]) * one) + (s->at & 3) / 2;
				} else {
					v[N_KIND] = K_OTHER | (s->rgb565 ? K_565 : s->rgba ? K_RGBA : 0) | (s->no_alpha || s->rgb565 || !r->blend ? K_OPAQUE : 0);
					v[N_U] = r->u0 + b[0] * r->ux + b[1] * r->uy; v[N_UX] = r->ux; v[N_UY] = r->uy; v[N_V] = r->v0 + b[0] * r->vx + b[1] * r->vy; v[N_VX] = r->vx; v[N_VY] = r->vy;
					if (s->rgb565 && s->at & 2) {
						e = -EINVAL; goto out;
					}
				}
			}
			if (r->blend && r->alpha != 255)
				v[N_KIND] |= K_ALPHA, v[N_SHIFT] = r->alpha;
			for (int d = 0; d < 12; d++)
				rec[d] = rec[d == 11 ? 29 : 17 + d] = v[d];
			rec[12] = (z - 2 - 32768) & 0xffff; rec[13] = x0 | y0 << 16; rec[14] = x1 | y0 << 16; rec[15] = x1 | y1 << 16; rec[16] = x0 | y1 << 16;
			memcpy(q, rec, 128); y[i] = (u32)((y1 - 8) & 0xfc00) << 16 | (u32)((x1 - 8) & 0xfc00) << 10 | (y0 & 0xfc00) | (x0 & 0xfc00) >> 6;
			if (a) {
				int d = bo(&j, a);

				if (d < 0) {
					e = -E2BIG; goto out;
				}
				j.rel2[j.nr2++] = (struct drm_tinygpu_reloc){ (ra + 128 * i) / 4 + N_BASE, bt, d, delta, TINYGPU_RELOC_HALF };
				j.rel2[j.nr2++] = (struct drm_tinygpu_reloc){ (ra + 128 * i) / 4 + 17 + N_BASE, bt, d, delta, TINYGPU_RELOC_HALF };
			}
			i++;
		}
		memset(cmd, 0, 4 * TINYGPU_P_WORDS); cmd[0] = TINYGPU_CMD_PASS | TINYGPU_P_WORDS << 16; cmd[TINYGPU_P_FLAGS] = TINYGPU_PASS_PIXEL_Y; cmd[TINYGPU_P_PAIRS] = i; cmd[TINYGPU_P_TEXSIZE] = 0x66; cmd[TINYGPU_P_SIZE] = b[2] | b[3] << 16;
		const u32 off = 2048 * b[1] + 2 * b[0];
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ j.nc + TINYGPU_P_PROG, TINYGPU_RELOC_CMDS, bp, rgba ? 4096 : 0, TINYGPU_RELOC_WORD };
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ j.nc + TINYGPU_P_FB, TINYGPU_RELOC_CMDS, bf, off, TINYGPU_RELOC_WORD };
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ j.nc + TINYGPU_P_RECORDS, TINYGPU_RELOC_CMDS, bt, ra, TINYGPU_RELOC_WORD };
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ j.nc + TINYGPU_P_YTABLE, TINYGPU_RELOC_CMDS, bt, ya, TINYGPU_RELOC_WORD };
		j.rel[j.nr++] = (struct drm_tinygpu_reloc){ j.nc + TINYGPU_P_CONST, TINYGPU_RELOC_CMDS, bf, off, TINYGPU_RELOC_HALF };
		j.nc += TINYGPU_P_WORDS; g->st.passes++; g->st.kept += !!keep; g->st.tiles += b[2] / 64 * (b[3] / 32); g->st.rects += i - keep;
	}
	memcpy(j.rel + j.nr, j.rel2, sizeof *j.rel * j.nr2);
	e = g->ws->submit(g->ws, j.cmd, j.nc, j.rel, j.nr + j.nr2, j.h, j.nb);
	if (nl)
		g->job[t - g->ring] = g->ws->sent;
out:
	free(lot); free(lu); free(j.cmd); free(j.rel); free(j.rel2); return e;
}
