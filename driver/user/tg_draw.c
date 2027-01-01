// SPDX-License-Identifier: MIT
/* see tg_draw.h */
#include <errno.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "tg_draw.h"

enum { W = 640, H = 480, MAXN = 28, MAXV = 76, GUARD = 64, LAUNCH = 992, DRAW = 4096, DEST = 152, UBO = 256, FAR = DRAW + 64 };
#define NOLINES 0x80007FFFu
#define ROUND(x, n) (((x) + (n) - 1) / (n) * (n))
static u32 bits(float f) { u32 u; memcpy(&u, &f, 4); return u; }
static float flt(u32 u) { float f; memcpy(&f, &u, 4); return f; }

/* ---- shaders */
struct tg_shader { u32 *file, stage, pixel_y, neighbours, record, frame, numbers; struct { const u32 *w; u32 n; } prog, data, in, out, slot, derived, scaled, desc, form; struct tg_bo code; u32 data_at; };

/* ---- a number that may be an address: v = the number for a buffer at 0, bo: which one, or NULL */
struct num { u32 v; const struct tg_bo *bo; int mode; };
/* the constant memory of one stage. Behind it what is only a number of the triangle (DRAW ..) */
struct cmem { u32 w[256]; struct num a[24]; u32 at[24], na; u32 blend[4]; };
static void c_addr(struct cmem *c, u32 byte, const struct tg_bo *bo, u32 delta) { c->at[c->na] = byte; c->a[c->na++] = (struct num){ delta, bo, TINYGPU_RELOC_BYTE }; }
static struct num c_get(const struct cmem *c, u32 byte)
{
	if (byte >= DRAW)
		return (struct num){ c->blend[(byte - DRAW) / 4 & 3], 0, 0 };
	for (u32 j = 0; j < c->na; j++)
		if (c->at[j] == byte)
			return c->a[j];
	return (struct num){ byte < 1024 ? c->w[byte / 4] : 0, 0, 0 };
}

struct draw {
	struct tg_state s; u32 first, n, *idx, nidx; struct tg_bo *tmp; u32 consts_at, out_at;		/* idx: three vertices a triangle, from first on */
};
struct pair { u32 draw; int pass, x[4], y[4], nv; u32 n[2][MAXN]; struct num adr[4]; int adr_n[4], na; int neg[2]; u32 far[2]; float zmin; };
struct pass { const struct tg_shader *fs; struct num slot[16]; u32 n; int depth, restore; };

struct tg_ctx {
	struct tg_winsys *ws; const struct tg_bo *frame; int cleared; u32 clear;
	int w, h, fw, fh, part, ready; u32 off; struct draw *d;	/* off: where in the frame what is drawn begins */
	 u32 nd, md; struct pair *p; u32 np, mp; struct pass *ps; u32 nps, mps;
	struct tg_bo tmp[2]; struct tg_stats st;
	u32 *far, nfar, mfar;									/* flat inputs that have no room among a triangle's numbers: they go behind the records */
	u32 *cmds, nc, mc; struct drm_tinygpu_reloc *rel, *rel2; u32 nr, mr, nr2, mr2; const struct tg_bo **bos; u32 nb, mb;		/* rel2: those in buffers (they come behind the others) */
};
#define GROW(p, n, m) ((n) < (m) ? 0 : !(p = realloc(p, sizeof *(p) * ((m) = 2 * (m) + 64))))

const struct tg_stats *tg_stats(const struct tg_ctx *c) { return &c->st; }
struct tg_ctx *tg_create(struct tg_winsys *ws) { struct tg_ctx *c = calloc(1, sizeof *c); if (c) c->ws = ws; return c; }

static void drop(struct tg_ctx *c, struct tg_bo *b) { if (b->handle) c->ws->destroy(c->ws, b); memset(b, 0, sizeof *b); }

static void forget(struct tg_ctx *c) { for (u32 k = 0; k < c->nd; k++) free(c->d[k].idx); c->nd = c->np = c->nps = c->nfar = 0; c->cleared = c->ready = 0; c->part = 0; }

void tg_destroy(struct tg_ctx *c)
{
	forget(c); c->ws->finish(c->ws); drop(c, c->tmp); drop(c, c->tmp + 1);
	free(c->d); free(c->p); free(c->ps); free(c->cmds); free(c->rel); free(c->rel2); free(c->bos); free(c->far); free(c);
}

struct tg_shader *tg_shader_load(struct tg_ctx *c, const void *file, size_t bytes)
{
	struct tg_shader *s = calloc(1, sizeof *s); u32 n = bytes / 4, at = 15, *f;

	if (!s || n < 15 || !(s->file = f = malloc(bytes)))
		goto bad;
	memcpy(f, file, bytes);
	if (f[0] != 0x48534754 || f[1] != 1)
		goto bad;
	s->stage = f[2] & 255; s->pixel_y = f[2] >> 8 & 1; s->neighbours = f[2] >> 9 & 1; s->record = f[3]; s->frame = f[4]; s->numbers = f[5];
	for (int k = 0; k < 9; k++) {
		if (f[6 + k] > n - at)
			goto bad;
		(&s->prog)[k].w = f + at; (&s->prog)[k].n = f[6 + k]; at += f[6 + k];
	}
	if (s->numbers > MAXN || s->slot.n > 16 || !s->prog.n || s->prog.n > (c->ws->more & TG_MORE_LONG ? 2048 : 1024))	/* (two words an instruction) */
		goto bad;
	s->data_at = ROUND(4 * s->prog.n, 32);
	if (c->ws->create(c->ws, s->data_at + 4 * s->data.n + 32, TINYGPU_BO_PROGRAM, &s->code))
		goto bad;
	memcpy(s->code.map, s->prog.w, 4 * s->prog.n); memcpy((char *)s->code.map + s->data_at, s->data.w, 4 * s->data.n);
	return s;
bad:
	if (s)
		free(s->file);
	free(s); return 0;
}
void tg_shader_free(struct tg_ctx *c, struct tg_shader *s) { if (s) { c->ws->finish(c->ws); drop(c, &s->code); free(s->file); free(s); } }

/* a formula of the file. Addresses take part as numbers: worked out for the buffer at 0 and at 65536; how much that changes the result says what became of the address (all of it, or half) */
struct env { const struct cmem *c; u32 sr[6]; const struct tg_bo *sr_bo; const struct tg_bo *cbo; u32 cat; const struct tg_bo *own; u32 own_at; const u32 *tri; };
static u32 eval1(const u32 *f, const struct env *e, u32 base, const struct tg_bo **bo)
{
	u32 st[16] = { 0 }; int n = 0;
/* (0x800000: any number would do, only the difference counts) */
#define A(b, v, h) (*bo = (b), ((v) + (0x800000 + base)) >> (h))

	for (; *f != 0x100; f++) {
		u32 op = *f, b, a;

		switch (op) {
		case 1: { struct num q = c_get(e->c, *++f); st[n++] = q.bo ? A(q.bo, q.v, 0) : q.v; break; }
		case 2: st[n++] = *++f; break;
		case 3: st[n++] = e->tri ? e->tri[*++f] : 0; break;
		case 4: { struct num q = c_get(e->c, f[1]); st[n++] = q.bo ? ((u32 *)q.bo->map)[(q.v + f[2]) / 4] : 0; f += 2; break; }	/* (a buffer of constants: known now) */
		case 5: ++f; st[n++] = *f == 2 ? A(e->sr_bo, e->sr[2], 0) : e->sr[*f]; break;
		case 6: st[n++] = A(e->cbo, e->cat, 1); break;
		case 7: case 8: st[n++] = A(e->own, e->own_at, 1); break;
		default:
			op -= 16;
			if (op >= 14 && (op <= 15 || (op >= 21 && op <= 25))) {
				a = st[n - 1];
				st[n - 1] = op == 14 ? bits((float)(int)a) : op == 15 ? bits((float)a) : op == 21 ? bits(1 / flt(a)) : op == 22 ? a & 0x7fffffff : op == 23 ? a ^ 0x80000000u : a;
				break;
			}
			b = st[--n]; a = st[n - 1];
			st[n - 1] = op == 0 ? a + b : op == 1 ? a - b : op == 2 ? a * b : op == 3 ? a & b : op == 4 ? a | b : op == 5 ? a ^ b : op == 6 ? a << (b & 31) : op == 7 ? a >> (b & 31) : op == 8 ? (u32)((int)a >> (b & 31))
				: op == 9 ? ((int)a < (int)b ? a : b) : op == 10 ? ((int)a > (int)b ? a : b) : op == 11 ? (a < b ? a : b) : op == 12 ? (a > b ? a : b) : op == 13 ? (u32)((uint64_t)a * b >> 32)
				: op == 16 ? bits(flt(a) + flt(b)) : op == 17 ? bits(flt(a) - flt(b)) : op == 18 ? bits(flt(a) * flt(b)) : op == 19 ? bits(fminf(flt(a), flt(b))) : op == 20 ? bits(fmaxf(flt(a), flt(b)))
				: op == 26 ? a == b : op == 27 ? a != b : op == 28 ? (int)a < (int)b : op == 29 ? (int)a <= (int)b : op == 30 ? a < b : a <= b;
		}
	}
	return st[0];
}
static int eval(const struct tg_shader *s, u32 at, const struct env *e, struct num *r)
{
	const struct tg_bo *bo = 0; u32 a = eval1(s->form.w + at, e, 0, &bo), b;

	*r = (struct num){ a, 0, 0 };
	if (!bo)
		return 0;
	b = eval1(s->form.w + at, e, 65536, &bo) - a;
	if (!b)
		return 0;
	if (b != 65536 && b != 32768)
		return -EINVAL;
	*r = b == 65536 ? (struct num){ a - 0x800000, bo, TINYGPU_RELOC_BYTE } : (struct num){ (a - 0x400000) * 2, bo, TINYGPU_RELOC_HALF };
	return 0;
}

/* ---- the job that is being made */
static int bo_no(struct tg_ctx *c, const struct tg_bo *b)
{
	for (u32 j = c->nb; j-- > 0;)
		if (c->bos[j]->handle == b->handle)
			return j;
	if (GROW(c->bos, c->nb, c->mb))
		return -1;
	c->bos[c->nb] = b; return c->nb++;
}
static int put(struct tg_ctx *c, struct num v)					/* a word of the commands */
{
	if (GROW(c->cmds, c->nc, c->mc) || GROW(c->rel, c->nr, c->mr))
		return -ENOMEM;
	if (v.bo) {
		int b = bo_no(c, v.bo);
		if (b < 0)
			return -ENOMEM;
		c->rel[c->nr++] = (struct drm_tinygpu_reloc){ c->nc, TINYGPU_RELOC_CMDS, b, v.v, v.mode }; v.v = 0;
	}
	c->cmds[c->nc++] = v.v; return 0;
}
static int put_at(struct tg_ctx *c, const struct tg_bo *where, u32 byte, struct num v)	/* a word of a buffer */
{
	int a, b;

	if (!v.bo) {
		((u32 *)where->map)[byte / 4] = v.v; return 0;
	}
	if (GROW(c->rel2, c->nr2, c->mr2) || (a = bo_no(c, where)) < 0 || (b = bo_no(c, v.bo)) < 0)
		return -ENOMEM;
	c->rel2[c->nr2++] = (struct drm_tinygpu_reloc){ byte / 4, a, b, v.v, v.mode }; return 0;
}
#define N(x) ((struct num){ (x), 0, 0 })
#define AT(b, d) ((struct num){ (d), (b), TINYGPU_RELOC_WORD })
static int send(struct tg_ctx *c)
{
	u32 *h; int r = -ENOMEM; struct drm_tinygpu_reloc *q = realloc(c->rel, sizeof *q * (c->mr = c->nr + c->nr2 + 1));

	if (!q || !(h = malloc(4 * c->nb + 4)))
		return r;
	c->rel = q; memcpy(q + c->nr, c->rel2, sizeof *q * c->nr2);
	for (u32 j = 0; j < c->nb; j++)
		h[j] = c->bos[j]->handle;
	r = c->ws->submit(c->ws, c->cmds, c->nc, q, c->nr + c->nr2, h, c->nb); free(h);
	c->nc = c->nr = c->nr2 = c->nb = 0; return r;
}

/* ---- textures: the levels one behind the other, each with a row and a texel more (read, not used: linear filtering, k138.py) */
int tg_texture_create(struct tg_ctx *c, struct tg_texture *t, u32 w, u32 h, const void *rgba, int mip)
{
	u32 at = 0, n = 0, a = w, b = h; int r;

	if (!w || !h || w > 2048 || h > 2048)
		return -EINVAL;
	*t = (struct tg_texture){ .w = w, .h = h };
	do {
		t->at[n++] = at; at = ROUND(at + 4 * (a * (b + 1) + 1), 32);
		if (a == 1 && b == 1)
			break;
		a = a > 1 ? a / 2 : 1; b = b > 1 ? b / 2 : 1;
	} while (mip);
	t->levels = n; r = c->ws->create(c->ws, at, 0, &t->bo);
	if (r)
		return r;
	memcpy(t->bo.map, rgba, 4 * w * h);
	for (u32 l = 0; l < n; l++, w = w > 1 ? w / 2 : 1, h = h > 1 ? h / 2 : 1) {
		u32 *q = (u32 *)((char *)t->bo.map + t->at[l]), *o = l + 1 < n ? (u32 *)((char *)t->bo.map + t->at[l + 1]) : 0, w2 = w > 1 ? w / 2 : 1, h2 = h > 1 ? h / 2 : 1;

		memcpy(q + w * h, q + w * (h - 1), 4 * w); q[w * (h + 1)] = q[w * h - 1];
		for (u32 y = 0; o && y < h2; y++)
			for (u32 x = 0; x < w2; x++) {
				u32 x1 = 2 * x + 1 < w ? 2 * x + 1 : w - 1, y1 = 2 * y + 1 < h ? 2 * y + 1 : h - 1, x0 = w > 1 ? 2 * x : 0, y0 = h > 1 ? 2 * y : 0, s = 0, k[4] = { q[y0 * w + x0], q[y0 * w + x1], q[y1 * w + x0], q[y1 * w + x1] };

				for (int b_ = 0; b_ < 32; b_ += 8)
					s |= ((k[0] >> b_ & 255) + (k[1] >> b_ & 255) + (k[2] >> b_ & 255) + (k[3] >> b_ & 255) + 2) / 4 << b_;
				o[y * w2 + x] = s;
			}
	}
	return 0;
}

/* ---- state */
void tg_target(struct tg_ctx *c, const struct tg_bo *f) { c->frame = f; c->w = c->fw = W; c->h = c->fh = H; if (!c->nd) c->cleared = 0; }
void tg_size(struct tg_ctx *c, int w, int h) { c->w = w; c->h = h; c->fw = ROUND(w, 64); c->fh = ROUND(h, 32); }
static u32 pack565(float r, float g, float b) { float v[3] = { r, g, b }; for (int k = 0; k < 3; k++) v[k] = v[k] > 0 ? v[k] < 1 ? v[k] : 1 : 0; return (u32)(v[0] * 31 + .5f) << 11 | (u32)(v[1] * 63 + .5f) << 5 | (u32)(v[2] * 31 + .5f); }
void tg_clear_bits(struct tg_ctx *c, u32 pixel) { forget(c); c->cleared = 1; c->clear = pixel & 0xffff; }
void tg_clear(struct tg_ctx *c, float r, float g, float b) { tg_clear_bits(c, pack565(r, g, b)); }

int tg_draw(struct tg_ctx *c, const struct tg_state *s, int mode, u32 first, u32 count, const uint16_t *index)
{
	struct draw d = { .s = *s }; u32 nt = count < 3 ? 0 : mode == TG_TRIANGLES ? count / 3 : count - 2, lo = ~0u, hi = 0;

	if (!s->vs || !s->fs || s->vs->stage != 0 || s->fs->stage != 1 || mode < 0 || mode > TG_TRIANGLE_FAN || (s->blend && !s->fs_blend) || !c->frame)
		return -EINVAL;
	if (!nt)
		return 0;
	if (GROW(c->d, c->nd, c->md) || !(d.idx = malloc(12 * nt)))
		return -ENOMEM;
	for (u32 k = 0; k < nt; k++) {
		u32 v[3];

		if (mode == TG_TRIANGLES)
			v[0] = 3 * k, v[1] = v[0] + 1, v[2] = v[0] + 2;
		else if (mode == TG_TRIANGLE_FAN)
			v[0] = 0, v[1] = k + 1, v[2] = k + 2;
		else
			v[0] = k & 1 ? k + 1 : k, v[1] = k & 1 ? k : k + 1, v[2] = k + 2;
		for (int j = 0; j < 3; j++) {
			u32 x = d.idx[3 * k + j] = index ? index[first + v[j]] : first + v[j];
			lo = x < lo ? x : lo; hi = x > hi ? x : hi;
		}
	}
	for (u32 k = 0; k < 3 * nt; k++)
		d.idx[k] -= lo;
	d.first = lo; d.n = hi - lo + 1; d.nidx = 3 * nt; c->d[c->nd++] = d; return 0;
}

/* ---- vertices */
static u32 desc_of(const struct tg_shader *s, u32 set, u32 binding)			/* byte of its descriptor, or 0 */
{
	for (u32 j = 0; j < s->desc.n; j += 2)
		if (s->desc.w[j] == (set << 16 | binding))
			return s->desc.w[j + 1];
	return 0;
}
static int vertices(struct tg_ctx *c)
{
	u32 at = 0, own = 0; int r = 0; struct tg_bo *t = c->tmp;

	for (u32 k = 0; k < c->nd; k++) {						/* its constant memory (as far as it is used), then the records, for whole warps */
		struct draw *d = c->d + k; u32 f = d->s.vs->frame * 256;

		d->consts_at = at; at += 1024; d->out_at = at = ROUND(at, 32); at += ROUND(d->s.vs->record * ROUND(d->n, 32), 32);
		own = f > own ? f : own; c->st.vertices += d->n;
	}
	own = ROUND(own, 4096);
	if (t->size < at + own + 4096) {
		drop(c, t); r = c->ws->create(c->ws, (at + own + 4096) * 3 / 2, 0, t);
		if (r)
			return r;
	}
	at = ROUND(at, 4096);
	for (u32 k = 0; k < c->nd && !r; k++) {
		struct draw *d = c->d + k; const struct tg_shader *s = d->s.vs; struct cmem m = { .na = 0 }; struct env e = { &m, { 0 }, t, t, d->consts_at, t, at, 0 };

		memcpy(m.w, d->s.vs_push, 128);
		for (int j = 0; j < 8; j++)
			if (d->s.vbo[j])
				c_addr(&m, 160 + 4 * j, d->s.vbo[j], d->s.vbo_at[j]);
		for (int j = 0; j < 4; j++)
			if (d->s.vs_ubo[j])
				c_addr(&m, UBO + 4 * j, d->s.vs_ubo[j], d->s.vs_ubo_at[j]);
		c_addr(&m, 148, &s->code, s->data_at);
		for (u32 j = 0; j < 256 && !r; j++)
			r = put_at(c, t, d->consts_at + 4 * j, c_get(&m, 4 * j));
		for (u32 v = 0; v < d->n && !r; v += LAUNCH) {
			u32 n = ROUND(d->n - v < LAUNCH ? d->n - v : LAUNCH, 32);

			e.sr[0] = d->first + v; e.sr[2] = d->out_at + s->record * v; c->st.launches++;
			r = put(c, N(TINYGPU_CMD_LAUNCH | TINYGPU_L_WORDS << 16)); r = r ? r : put(c, AT(&s->code, 0)); r = r ? r : put(c, N(n));
			for (u32 j = 0; j < 16 && !r; j++) {
				struct num q = N(0);

				if (j < s->slot.n)
					r = eval(s, s->slot.w[j], &e, &q);
				r = r ? r : put(c, q);
			}
		}
	}
	r = r ? r : send(c);
	return r ? r : c->ws->finish(c->ws);
}

/* ---- triangles */
struct vtx { float p[4], a[MAXV]; };							/* place in the frame times w, depth 0 .. 1 times w, w; inputs of the pixel shader */

static float side(const struct vtx *v, int k, const float *box)			/* >= 0: inside */
{
	const float *p = v->p;
	return k == 0 ? p[3] - 1e-6f : k == 1 ? p[2] - box[4] * p[3] : k == 2 ? box[5] * p[3] - p[2] : k == 3 ? p[0] - box[0] * p[3] : k == 4 ? box[1] * p[3] - p[0] : k == 5 ? p[1] - box[2] * p[3] : box[3] * p[3] - p[1];
}

/* two convex polygons, 12.4: do they share an area? (Edges and corners alone do not count) */
static int apart(const int *x, const int *y, int n, const int *u, const int *v, int m)
{
	int64_t area = 0;

	for (int j = 0; j < n; j++)
		area += (int64_t)x[j] * y[(j + 1) % n] - (int64_t)x[(j + 1) % n] * y[j];
	for (int j = 0; j < n; j++) {
		int q = (j + 1) % n, out = 1; int64_t a = x[q] - x[j], b = y[q] - y[j];

		if (!a && !b)
			continue;
		for (int k = 0; k < m && out; k++) {
			int64_t s = a * (v[k] - y[j]) - b * (u[k] - x[j]);
			out = area < 0 ? s >= 0 : s <= 0;
		}
		if (out)
			return 1;
	}
	return 0;
}
static int overlap(const struct pair *a, const struct pair *b)
{
	int A[4] = { a->x[0], a->x[0], a->y[0], a->y[0] }, B[4] = { b->x[0], b->x[0], b->y[0], b->y[0] };

	for (int j = 1; j < 4; j++) {							/* (boxes first) */
		if (j < a->nv) { A[0] = a->x[j] < A[0] ? a->x[j] : A[0]; A[1] = a->x[j] > A[1] ? a->x[j] : A[1]; A[2] = a->y[j] < A[2] ? a->y[j] : A[2]; A[3] = a->y[j] > A[3] ? a->y[j] : A[3]; }
		if (j < b->nv) { B[0] = b->x[j] < B[0] ? b->x[j] : B[0]; B[1] = b->x[j] > B[1] ? b->x[j] : B[1]; B[2] = b->y[j] < B[2] ? b->y[j] : B[2]; B[3] = b->y[j] > B[3] ? b->y[j] : B[3]; }
	}
	if (A[1] <= B[0] || B[1] <= A[0] || A[3] <= B[2] || B[3] <= A[2])
		return 0;
	return !apart(a->x, a->y, a->nv, b->x, b->y, b->nv) && !apart(b->x, b->y, b->nv, a->x, a->y, a->nv);
}

static int same(const struct num *a, const struct num *b, int n)
{
	for (int j = 0; j < n; j++)
		if (a[j].v != b[j].v || a[j].bo != b[j].bo || (a[j].bo && a[j].mode != b[j].mode))
			return 0;
	return 1;
}

static void consts(struct tg_ctx *c, const struct draw *d, const struct tg_shader *fs, int blend, const int *level, struct cmem *m)
{
	static const float F[4][2] = { { 0, 0 }, { 1, 0 }, { 0, 1 }, { 1, -1 } };	/* f + g * alpha */

	m->na = 0; memset(m->w, 0, sizeof m->w); memcpy(m->w, d->s.fs_push, 128); c_addr(m, DEST, c->frame, c->off); c_addr(m, 148, &fs->code, fs->data_at);
	for (int j = 0; j < 4; j++)
		if (d->s.fs_ubo[j])
			c_addr(m, UBO + 4 * j, d->s.fs_ubo[j], d->s.fs_ubo_at[j]);
	for (int j = 0; j < 4; j++) {
		u32 at = desc_of(fs, 1, j); const struct tg_texture *t = d->s.tex[j]; int l = level[j];

		if (!at || !t || at + 12 > 1024)
			continue;
		u32 w = t->w >> l ? t->w >> l : 1, h = t->h >> l ? t->h >> l : 1;
		c_addr(m, at, &t->bo, t->at[l]); m->w[at / 4 + 1] = 4 * w * h; m->w[at / 4 + 2] = w | h << 16;
	}
	for (int j = 0; j < 2; j++) {
		m->blend[j] = bits(blend ? F[d->s.src][j] : !j); m->blend[2 + j] = bits(blend ? F[d->s.dst][j] : 0);
	}
}

/* the numbers of the triangle (a, b, c) for the pixel program: planes from a's corner, steps for 1/16 pixel */
static int numbers(struct tg_ctx *c, const struct tg_shader *fs, const struct vtx *const v[3], const int *x, const int *y, const float *z, const struct cmem *m, struct pair *p, int t)
{
	float n[MAXN + 3] = { 0 }, X1 = x[1] - x[0], X2 = x[2] - x[0], Y1 = y[1] - y[0], Y2 = y[2] - y[0], area = X1 * Y2 - X2 * Y1, k = 1 / area, rw[3], far[MAXV]; u32 nf = 0; struct env e = { m, { 0 }, 0, 0, 0, 0, 0, 0 };
#define PLANE(at, a0, a1, a2) do { float q0 = (a0), d1 = (a1) - q0, d2 = (a2) - q0; n[at] = q0; n[(at) + 1] = (d1 * Y2 - d2 * Y1) * k; n[(at) + 2] = (d2 * X1 - d1 * X2) * k; } while (0)

	for (int j = 0; j < 3; j++)
		rw[j] = 1 / v[j]->p[3];
	PLANE(0, z[0], z[1], z[2]); PLANE(3, rw[0], rw[1], rw[2]);
	for (u32 j = 0, a = 0; j < fs->in.n; j += 4) {
		const u32 *q = fs->in.w + j; u32 at = q[3];

		if (q[2] == 3)
			continue;
		if (q[2] == 4)
			far[at] = v[0]->a[a], nf++;
		else if (q[2] == 2)
			n[at] = v[0]->a[a];
		else if (q[2] == 1)
			PLANE(at, v[0]->a[a], v[1]->a[a], v[2]->a[a]);
		else
			PLANE(at, v[0]->a[a] * rw[0], v[1]->a[a] * rw[1], v[2]->a[a] * rw[2]);
		a++;
	}
	for (u32 j = 0; j < fs->scaled.n; j += 4) {
		const u32 *q = fs->scaled.w + j; struct num s; float f = flt(q[1]), a;

		if (eval(fs, q[2], &e, &s) || s.bo)
			return -EINVAL;
		a = flt(s.v);
		for (int i = 0; i < 3; i++)
			n[q[0] + i] = n[q[0] + i] * f + (q[3] ? a * n[3 + i] : i ? 0 : a);
	}
	if (nf) {									/* (mostly the same as the last triangle's) */
		if (nf & 1)
			far[nf++] = 0;							/* (each triangle's at a multiple of 8 bytes: LD2) */
		if (c->nfar < nf || memcmp(c->far + c->nfar - nf, far, 4 * nf)) {
			while (c->nfar + nf > c->mfar)
				if (!(c->far = realloc(c->far, 4 * (c->mfar = 2 * c->mfar + 1024))))
					return -ENOMEM;
			memcpy(c->far + c->nfar, far, 4 * nf); c->nfar += nf;
		}
		p->far[t] = c->nfar - nf;
	}
	memcpy(p->n[t], n, sizeof p->n[t]);
	e.tri = p->n[t];
	for (u32 j = 0; j < fs->derived.n; j += 2) {
		struct num b;

		if (eval(fs, fs->derived.w[j + 1], &e, &b) || b.bo)
			return -EINVAL;
		b = c_get(m, b.v); if (b.bo) return -EINVAL;
		p->n[t][fs->derived.w[j]] = b.v;
	}
	p->na = 0;
	for (u32 j = 0; j < fs->in.n; j += 4) {
		const u32 *q = fs->in.w + j; struct num b;

		if (q[2] != 3)
			continue;
		b = c_get(m, q[1]);
		if (b.bo) {
			if (p->na == 4)
				return -EINVAL;
			p->adr[p->na] = b; p->adr_n[p->na++] = q[3]; p->n[t][q[3]] = 0;
		} else {
			p->n[t][q[3]] = b.v;
		}
	}
	return 0;
}

static struct pass *new_pass(struct tg_ctx *c, const struct tg_shader *fs, const struct num *slot, int depth)
{
	struct pass *q;

	if (GROW(c->ps, c->nps, c->mps))
		return 0;
	q = c->ps + c->nps++; memset(q, 0, sizeof *q); q->fs = fs; memcpy(q->slot, slot, sizeof q->slot); q->depth = depth;
	return q;
}

/* the program for a polygon, its constants and what is in c[16] .. */
static int choose(struct tg_ctx *c, const struct draw *d, int blend, int later, const int *level, struct cmem *m, struct num *slot, const struct tg_shader **fs)
{
	const struct tg_shader *f = blend || later ? d->s.fs_blend : d->s.fs; struct env e = { m, { 0 }, 0, &f->code, 0, 0, 0, 0 }; int r = 0;

	if (!f)
		return -EINVAL;
	consts(c, d, f, blend, level, m); memset(slot, 0, 16 * sizeof *slot);
	for (u32 j = 0; j < f->slot.n && !r; j++)
		r = eval(f, f->slot.w[j], &e, slot + j);
	*fs = f; return r;
}

static int fits(const struct pass *q, const struct tg_shader *fs, const struct num *slot, int depth) { return q->fs == fs && q->depth == depth && same(q->slot, slot, 16) && q->n < 4000; }

/* one polygon of three or four corners goes into the last pass, or a new one */
static int add(struct tg_ctx *c, u32 dn, const struct vtx *const *v, int nv)
{
	const struct draw *d = c->d + dn; int blend = d->s.blend && !(d->s.src == TG_ONE && d->s.dst == TG_ZERO), later, level[4] = { 0 }, r; float z[4]; struct cmem m; struct num slot[16]; struct pair p; struct pass *q;
	const struct tg_shader *fs = 0;

	p.draw = dn; p.nv = nv; p.zmin = 1;
	for (int j = 0; j < nv; j++) {
		float rw = 1 / v[j]->p[3];

		p.x[j] = lrintf(16 * v[j]->p[0] * rw); p.y[j] = lrintf(16 * v[j]->p[1] * rw); z[j] = v[j]->p[2] * rw;
	}
	int64_t A[2] = { 0, 0 }; int nt = nv - 2, n0;
	for (int t = 0; t < nt; t++)
		A[t] = (int64_t)(p.x[t + 1] - p.x[0]) * (p.y[t + 2] - p.y[0]) - (int64_t)(p.x[t + 2] - p.x[0]) * (p.y[t + 1] - p.y[0]);
	if (nt == 2 && !A[1])								/* (a corner that fell onto an edge) */
		nt = 1, p.nv = 3;
	else if (nt == 2 && !A[0]) {
		const struct vtx *const w[3] = { v[0], v[2], v[3] }; return add(c, dn, w, 3);
	}
	if (!A[0])
		return 0;
	for (n0 = 0; n0 < 4; n0++) {							/* the level of detail: texels a pixel, by the areas */
		const struct tg_texture *t = d->s.tex[n0]; int loc = d->s.tex_coord[n0], a = 0, u = -1, w = -1; float g;

		if (!t || t->levels < 2 || loc < 0)
			continue;
		for (u32 j = 0; j < d->s.fs->in.n; j += 4)
			if (d->s.fs->in.w[j + 2] != 3) {
				if (d->s.fs->in.w[j] == (u32)loc && d->s.fs->in.w[j + 1] < 2)
					*(d->s.fs->in.w[j + 1] ? &w : &u) = a;
				a++;
			}
		if (u < 0 || w < 0)
			continue;
		g = fabsf((v[1]->a[u] - v[0]->a[u]) * (v[2]->a[w] - v[0]->a[w]) - (v[2]->a[u] - v[0]->a[u]) * (v[1]->a[w] - v[0]->a[w])) * t->w * t->h * 256 / fabsf((float)A[0]);
		level[n0] = g > 1 ? (int)(.5f * log2f(g) + .5f) : 0;
		level[n0] = level[n0] < (int)t->levels ? level[n0] : (int)t->levels - 1;
	}

	/* Which pass. One that has the same program and constants and is not before anything that lies under the polygon; behind it if the polygon wants to know the colour there, or if the depth would
	 * not tell which is nearer. The first pass may begin with a cleared picture and then has the plain program; it can not blend */
	int lo = 0, at = -1, last = c->nps - 1;

	if (!c->nps && blend && c->cleared) {
		struct num none[16] = { { 0 } };

		if (!new_pass(c, d->s.fs, none, 0))
			return -ENOMEM;
		last = 0;
	}
	for (int turn = 0; turn < 2 && at < 0; turn++) {				/* first with the plain program (only the first pass can have it), then with the other */
		later = !c->cleared || turn;
		if (turn && !c->cleared)
			break;
		if (!later && (blend || last > 0 || (last == 0 && !c->ps[0].n)))
			continue;
		if ((r = choose(c, d, blend, later, level, &m, slot, &fs)))
			return r;
		if (last < 0) {
			at = 0;
		} else if (!blend && fits(c->ps + last, fs, slot, d->s.depth_test)) {
			at = last;							/* (always right; a mesh does not need to look at all that was drawn before) */
		} else if (later) {
			for (u32 j = c->np; j-- > 0 && lo <= last;) {
				const struct pair *o = c->p + j; int need = o->pass + (blend || d->s.depth_test != c->ps[o->pass].depth);

				if (need > lo && overlap(o, &p))
					lo = need;
			}
			for (int j = lo > 1 || !c->cleared ? lo : 1; j <= last && at < 0; j++)
				if (fits(c->ps + j, fs, slot, d->s.depth_test))
					at = j;
			at = at < 0 ? last + 1 : at;
		}
	}
	if (at > last) {
		for (int j = 0; j <= last && d->s.depth_test; j++)
			if (c->ps[j].depth && c->ps[j].n) {
				c->st.lost_depth++; break;
			}
		if (!new_pass(c, fs, slot, d->s.depth_test))
			return -ENOMEM;
		c->ps[at].restore = later;
	}
	q = c->ps + at; p.pass = at;
	/* without a depth test: each draw call nearer than the last one, and in one that overlaps itself each polygon */
	if (!d->s.depth_test)
		for (int j = 0; j < nv; j++)
			z[j] = (65000 - 8 * (q->n + 1)) / 65535.f;
	for (int j = 0; j < p.nv; j++)
		p.zmin = z[j] < p.zmin ? z[j] : p.zmin;
	for (int t = 0; t < nt; t++) {
		const struct vtx *w[3] = { v[0], v[t + 1], v[t + 2] }; int x[3] = { p.x[0], p.x[t + 1], p.x[t + 2] }, y[3] = { p.y[0], p.y[t + 1], p.y[t + 2] }; float zz[3] = { z[0], z[t + 1], z[t + 2] };

		p.neg[t] = A[t] < 0;
		if ((r = numbers(c, fs, w, x, y, zz, &m, &p, t)))
			return r;
	}
	if (GROW(c->p, c->np, c->mp))
		return -ENOMEM;
	c->p[c->np++] = p; q->n++; c->st.triangles += nt; return 0;
}

/* where a draw call may draw at all: viewport, scissor, frame */
static void room(const struct tg_ctx *c, const struct tg_state *s, float *box)
{
	const float *vp = s->viewport; const int *q = s->scissor;

	box[0] = fmaxf(vp[0], 0); box[1] = fminf(vp[0] + vp[2], c->w); box[2] = fmaxf(c->h - vp[1] - fmaxf(vp[3], 0), 0); box[3] = fminf(c->h - vp[1] - fminf(vp[3], 0), c->h);
	if (s->scissor_on) {
		box[0] = fmaxf(box[0], q[0]); box[1] = fminf(box[1], q[0] + q[2]); box[2] = fmaxf(box[2], c->h - q[1] - q[3]); box[3] = fminf(box[3], c->h - q[1]);
	}
}

/* the box around all triangles, and the draw calls moved so that its tiles are the whole frame */
static int part(struct tg_ctx *c)
{
	float all[4] = { 1e9f, -1e9f, 1e9f, -1e9f }; int b[4], ox, oy, w, h;

	for (u32 k = 0; k < c->nd; k++) {
		const struct draw *d = c->d + k; const struct tg_shader *vs = d->s.vs; const float *vp = d->s.viewport; int pw[4] = { -1, -1, -1, -1 }, behind = 0; const char *out = (const char *)c->tmp[0].map + d->out_at; float box[4], v[4] = { 1e9f, -1e9f, 1e9f, -1e9f };

		room(c, &d->s, box);
		for (u32 j = 0; j < vs->out.n; j += 3)
			if (vs->out.w[j] == 0x100)
				pw[vs->out.w[j + 1]] = vs->out.w[j + 2];
		if (pw[0] < 0 || pw[1] < 0 || pw[3] < 0)
			return -EINVAL;
		for (u32 t = 0; t < d->nidx && !behind; t++) {
			const float *q = (const float *)(out + vs->record * d->idx[t]); float r = 1 / q[pw[3]], x = vp[0] + (q[pw[0]] * r + 1) * vp[2] / 2, y = c->h - vp[1] - (q[pw[1]] * r + 1) * vp[3] / 2;

			if (!(q[pw[3]] > 1e-6f) || !(fabsf(x) < 1e6f) || !(fabsf(y) < 1e6f))	/* (cut at the eye: it may reach anywhere) */
				behind = 1;
			v[0] = fminf(v[0], x); v[1] = fmaxf(v[1], x); v[2] = fminf(v[2], y); v[3] = fmaxf(v[3], y);
		}
		if (!behind) {
			box[0] = fmaxf(box[0], v[0] - .125f); box[1] = fminf(box[1], v[1] + .125f); box[2] = fmaxf(box[2], v[2] - .125f); box[3] = fminf(box[3], v[3] + .125f);
		}
		if (box[0] < box[1] && box[2] < box[3]) {
			all[0] = fminf(all[0], box[0]); all[1] = fmaxf(all[1], box[1]); all[2] = fminf(all[2], box[2]); all[3] = fmaxf(all[3], box[3]);
		}
	}
	if (all[0] >= all[1] || all[2] >= all[3]) {						/* nothing is seen */
		memset(c->st.box, 0, sizeof b); return 0;
	}
	b[0] = all[0]; b[1] = all[2]; b[2] = all[1]; b[2] += b[2] < all[1]; b[3] = all[3]; b[3] += b[3] < all[3]; memcpy(c->st.box, b, sizeof b);
	ox = c->part > 1 ? b[0] & ~63 : 0; oy = c->part > 1 ? b[1] & ~31 : 0; w = ROUND(b[2], 64); h = ROUND(b[3], 32); w = (w < c->w ? w : c->w) - ox; h = (h < c->h ? h : c->h) - oy;
	for (u32 k = 0; k < c->nd; k++) {							/* (y counts from below) */
		struct tg_state *s = &c->d[k].s; int up = h + oy - c->h;

		s->viewport[0] -= ox; s->viewport[1] += up; s->scissor[0] -= ox; s->scissor[1] += up;
	}
	c->off = 2048 * oy + 2 * ox; c->w = w; c->h = h; c->fw = ROUND(w, 64); c->fh = ROUND(h, 32); return 0;
}

static int triangles(struct tg_ctx *c)
{
	int r = 0;

	for (u32 k = 0; k < c->nd && !r; k++) {
		const struct draw *d = c->d + k; const struct tg_shader *vs = d->s.vs, *fs = d->s.fs; const float *vp = d->s.viewport; int pw[4] = { -1, -1, -1, -1 }, aw[MAXV], na = 0; const char *out = (const char *)c->tmp[0].map + d->out_at;
		/* what may be drawn: viewport, scissor, frame. Where that ends with the frame there is room behind it: fewer triangles to cut */
		float box[6] = { 0, 0, 0, 0, 0, 1 };

		room(c, &d->s, box);
		if (box[0] >= box[1] || box[2] >= box[3])
			continue;
		if (box[0] <= 0) box[0] = -GUARD;
		if (box[1] >= c->w) box[1] = c->fw + GUARD;
		if (box[2] <= 0) box[2] = -GUARD;
		if (box[3] >= c->h) box[3] = c->fh + GUARD;
		for (u32 j = 0; j < vs->out.n; j += 3)
			if (vs->out.w[j] == 0x100)
				pw[vs->out.w[j + 1]] = vs->out.w[j + 2];
		for (u32 j = 0; j < fs->in.n; j += 4)
			if (fs->in.w[j + 2] != 3) {
				aw[na] = -1;
				for (u32 q = 0; q < vs->out.n; q += 3)
					if (vs->out.w[q] == fs->in.w[j] && vs->out.w[q + 1] == fs->in.w[j + 1])
						aw[na] = vs->out.w[q + 2];
				na++;
			}
		if (pw[0] < 0 || pw[1] < 0 || pw[2] < 0 || pw[3] < 0)
			return -EINVAL;
		struct vtx quad[4]; int nq = 0;						/* the triangle before, waiting for one that makes it a quadrilateral */
#define EMIT() do { if (nq) { const struct vtx *w_[4] = { quad, quad + 1, quad + 2, quad + 3 }; r = add(c, k, w_, nq); nq = 0; } } while (0)
		u32 last[3] = { 0 };
		for (u32 t = 0; t < d->nidx && !r; t += 3) {
			struct vtx v[2][12]; int n = 3, cut = 0, in = 0; const u32 *ix = d->idx + t; float a;

			for (int j = 0; j < 3; j++) {
				const float *q = (const float *)(out + vs->record * ix[j]); struct vtx *o = v[0] + j; float w = q[pw[3]];

				o->p[0] = w * (vp[0] + vp[2] / 2) + q[pw[0]] * vp[2] / 2; o->p[1] = w * (c->h - vp[1] - vp[3] / 2) - q[pw[1]] * vp[3] / 2;
				o->p[2] = q[pw[2]]; o->p[3] = w;
				for (int i = 0; i < na; i++)
					o->a[i] = aw[i] < 0 ? 0 : q[aw[i]];
			}
			box[4] = -1; box[5] = 1;						/* (OpenGL's: -w .. w) */
			for (int s = 0; s < 7 && n; s++) {
				const struct vtx *a_ = v[in]; struct vtx *b = v[!in]; int m = 0, some = 0; float f[12];

				for (int j = 0; j < n; j++)
					f[j] = side(a_ + j, s, box), some |= !(f[j] >= 0);
				if (!some)
					continue;
				cut = 1;
				for (int j = 0; j < n; j++) {
					int q = (j + 1) % n;

					if (f[j] >= 0)
						b[m++] = a_[j];
					if ((f[j] >= 0) != (f[q] >= 0)) {			/* (from the inside out, so that two triangles cut a common edge at the same place) */
						const struct vtx *A = f[j] >= 0 ? a_ + j : a_ + q, *B = f[j] >= 0 ? a_ + q : a_ + j; float fa = f[j] >= 0 ? f[j] : f[q], fb = f[j] >= 0 ? f[q] : f[j], u = fa / (fa - fb);

						for (int i = 0; i < 4; i++)
							b[m].p[i] = A->p[i] + u * (B->p[i] - A->p[i]);
						for (int i = 0; i < na; i++)
							b[m].a[i] = A->a[i] + u * (B->a[i] - A->a[i]);
						m++;
					}
				}
				n = m; in = !in;
			}
			c->st.clipped += cut;
			if (n < 3)
				continue;
			a = 0;
			for (int j = 0; j < n; j++) {						/* depth: -w .. w to the range */
				struct vtx *o = v[in] + j; float w = o->p[3], zn = d->s.depth_range[0], zf = d->s.depth_range[1];

				o->p[2] = (w * (zn + zf) + o->p[2] * (zf - zn)) * .5f * (65532 / 65535.f);
				o->p[2] = o->p[2] > 0 ? o->p[2] : 0;
			}
			for (int j = 1; j < n - 1; j++) {
				const struct vtx *o = v[in]; float r0 = 1 / o->p[3], r1 = 1 / o[j].p[3], r2 = 1 / o[j + 1].p[3], x0 = o->p[0] * r0, y0 = o->p[1] * r0;
				a += (o[j].p[0] * r1 - x0) * (o[j + 1].p[1] * r2 - y0) - (o[j + 1].p[0] * r2 - x0) * (o[j].p[1] * r1 - y0);
			}
			/* (y goes down here: counter-clockwise is a < 0) */
			if (d->s.cull && (d->s.cull == TG_CULL_FRONT) == ((a < 0) != !!d->s.front_cw)) {
				c->st.culled++; continue;
			}
			if (!cut && nq == 3) {							/* two whole triangles with a common edge: (v0, v1, v2), (v0, v2, v3) */
				int i, j = 0, ok = 0;

				for (i = 0; i < 3 && !ok; i++)
					for (j = 0; j < 3 && !ok; j++)
						ok = last[i] == ix[j] && last[(i + 2) % 3] == ix[(j + 1) % 3] && ix[(j + 2) % 3] != last[(i + 1) % 3];
				if (ok) {
					struct vtx q[4]; i--, j--;
					q[0] = quad[i]; q[1] = quad[(i + 1) % 3]; q[2] = quad[(i + 2) % 3]; q[3] = v[in][(j + 2) % 3];
					/* (flat inputs are the first corner's: only where both have the same) */
					for (u32 g = 0, h = 0; g < fs->in.n; g += 4)
						if (fs->in.w[g + 2] != 3) {
							if (fs->in.w[g + 2] == 2 || fs->in.w[g + 2] == 4)
								ok &= quad[0].a[h] == v[in][0].a[h] && quad[0].a[h] == q[0].a[h];
							h++;
						}
					int sx = 1;						/* and only a convex one */
					float X[4], Y[4], s0 = 0;
					for (int g = 0; g < 4; g++)
						X[g] = q[g].p[0] / q[g].p[3], Y[g] = q[g].p[1] / q[g].p[3];
					for (int g = 0; g < 4 && sx; g++) {
						float s = (X[(g + 1) % 4] - X[g]) * (Y[(g + 2) % 4] - Y[(g + 1) % 4]) - (X[(g + 2) % 4] - X[(g + 1) % 4]) * (Y[(g + 1) % 4] - Y[g]);
						sx = s != 0 && (!g || (s > 0) == (s0 > 0)); s0 = s;
					}
					if (ok && sx) {
						memcpy(quad, q, sizeof q); nq = 4; EMIT(); continue;
					}
				}
			}
			EMIT();
			if (cut) {
				for (int j = 1; j + 1 < n && !r; j += 2) {
					nq = j + 2 < n ? 4 : 3; quad[0] = v[in][0]; quad[1] = v[in][j]; quad[2] = v[in][j + 1];
					if (nq == 4)
						quad[3] = v[in][j + 2];
					for (u32 g = 0, h = 0; g < fs->in.n; g += 4)
						if (fs->in.w[g + 2] != 3) {			/* (flat: the triangle's first corner, which may be cut off) */
							if (fs->in.w[g + 2] == 2 || fs->in.w[g + 2] == 4)
								quad[0].a[h] = v[0][0].a[h];
							h++;
						}
					EMIT();
				}
			} else {
				nq = 3; memcpy(quad, v[in], 3 * sizeof *quad); memcpy(last, ix, sizeof last);
			}
		}
		if (!r)
			EMIT();
	}
	return r;
}

/* ---- the passes */
static void record(const struct tg_shader *fs, const struct pair *p, u32 *r, u32 *y)
{
	int big = fs->numbers > 12, lx = p->x[0], hx = lx, ly = p->y[0], hy = ly;

	for (int t = 0; t < 2; t++)
		for (int k = 0; k < (big ? 28 : 12) && t < p->nv - 2; k++)
			r[k > 11 ? 20 + 16 * t + k : !t ? k : k == 11 ? 29 : 17 + k] = p->n[t][k];
	r[12] = (((u32)(int)(65535 * p->zmin) - 2 - 32768) & 0xffff) | (u32)p->neg[0] << 31 | (u32)(p->nv == 4 && p->neg[1]) << 30;
	for (int k = 0; k < 4; k++) {
		int q = k < p->nv ? k : 0;

		r[13 + k] = (p->x[q] & 0xffff) | (u32)p->y[q] << 16;
		lx = p->x[q] < lx ? p->x[q] : lx; hx = p->x[q] > hx ? p->x[q] : hx; ly = p->y[q] < ly ? p->y[q] : ly; hy = p->y[q] > hy ? p->y[q] : hy;
	}
	y[0] = (u32)((hy - 8) & 0xfc00) << 16 | (u32)((hx - 8) & 0xfc00) << 10 | (ly & 0xfc00) | (lx & 0xfc00) >> 6;
	if (big)
		y[1] = NOLINES;
}

/* the tiles that a pass draws in: x, y, width, height. Only if the whole need not be written (tg_part), and the first pass writes a cleared picture */
static void tiles(const struct tg_ctx *c, int k, int *b)
{
	int lx = 1 << 30, ly = 1 << 30, hx = 0, hy = 0;

	b[0] = b[1] = 0; b[2] = c->fw; b[3] = c->fh;
	if (!c->part || (c->cleared && !k) || !c->ps[k].n)
		return;
	for (u32 i = 0; i < c->np; i++)
		for (int j = 0; j < c->p[i].nv && c->p[i].pass == k; j++) {
			const struct pair *p = c->p + i;

			lx = p->x[j] < lx ? p->x[j] : lx; hx = p->x[j] > hx ? p->x[j] : hx; ly = p->y[j] < ly ? p->y[j] : ly; hy = p->y[j] > hy ? p->y[j] : hy;
		}
	if (c->part > 1) {									/* (planes begin at a corner of their triangle: only corners and the frame move) */
		b[0] = lx > 0 ? lx >> 4 & ~63 : 0; b[1] = ly > 0 ? ly >> 4 & ~31 : 0;
	}
	hx = ROUND((hx + 15) >> 4, 64); hy = ROUND((hy + 15) >> 4, 32); hx = hx < c->fw ? hx : c->fw; hy = hy < c->fh ? hy : c->fh;
	if (hx <= b[0] || hy <= b[1])								/* (outside: one tile, which stays as it is) */
		b[0] = b[1] = 0, hx = 64, hy = 32;
	b[2] = hx - b[0]; b[3] = hy - b[1];
}

static int passes(struct tg_ctx *c)
{
	u32 at = 0; int r = 0; struct tg_bo *t = c->tmp + 1; struct tg_shader *any = c->d ? c->d[0].s.fs : 0;

	if (!c->nps && !c->cleared)
		return 0;									/* (nothing but polygons without an area or outside: the picture stays) */
	if (!c->nps && !any)
		return -EINVAL;									/* (a clear alone: draw something outside the frame) */
	if (!c->nps) {
		struct num none[16] = { { 0 } };

		if (!new_pass(c, any, none, 0))
			return -ENOMEM;
	}
	for (u32 k = 0; k < c->nps; k++) {
		u32 n = c->ps[k].n + (c->ps[k].restore || !c->ps[k].n), b = c->ps[k].fs->numbers > 12; at = ROUND(at + n * (128 << b) + ROUND(n * (4 << b), 256), 256);
	}
	u32 fa = at = ROUND(at, 8); at += 4 * c->nfar;
	if (t->size < at) {
		c->ws->finish(c->ws); drop(c, t); r = c->ws->create(c->ws, at * 3 / 2, 0, t);
		if (r)
			return r;
	} else if ((r = c->ws->finish(c->ws))) {
		return r;
	}
	at = 0;
	if (c->nfar)
		memcpy((char *)t->map + fa, c->far, 4 * c->nfar);
	for (u32 k = 0; k < c->nps && !r; k++) {
		struct pass *q = c->ps + k; const struct tg_shader *fs = q->fs; int big = fs->numbers > 12, add1 = q->restore || !q->n, b[4]; u32 n = q->n + add1, ra = at, ya = at + n * (128 << big), *y = (u32 *)((char *)t->map + ya);

		tiles(c, k, b); const u32 off = 2048 * b[1] + 2 * b[0];
		at = ROUND(ya + ROUND(n * (4 << big), 256), 256);		/* (records begin at a multiple of 256, and there may be an odd number of 128 bytes) */
		for (u32 j = 0; j < (at - ya) / 4; j++)
			y[j] = NOLINES;
		for (u32 j = 0, from = 0; j < n && !r; j++) {
			u32 w[64] = { 0 }; struct pair z, moved; const struct pair *p = 0;

			for (u32 i = add1 && j == n - 1 ? 0 : from; i < c->np && q->n && !p; i++)	/* the pass's next polygon (or its first once more, for the one that comes after all) */
				if (c->p[i].pass == (int)k) {
					p = c->p + i; from = i + 1;
				}

			if (add1 && j == n - 1) {					/* the whole frame, behind everything: the colour that is there. Last, so only where nothing was drawn */
				const int W = 16 * (c->w - b[0] < b[2] ? c->w - b[0] : b[2]), H = 16 * (c->h - b[1] < b[3] ? c->h - b[1] : b[3]), X[4] = { 0, W, W, 0 }, Y[4] = { 0, 0, H, H };

				if (!q->restore)
					continue;
				z = p ? *p : (struct pair){ 0 }; memcpy(z.x, X, sizeof X); memcpy(z.y, Y, sizeof Y); z.nv = 4; z.zmin = 65530 / 65535.f; z.neg[0] = z.neg[1] = 0;
				for (int s = 0; s < 2; s++) {
					float d = z.zmin; u32 keep[MAXN];

					memcpy(keep, z.n[0], sizeof keep); memset(z.n[s], 0, sizeof z.n[s]);
					for (u32 i = 0; i < fs->in.n; i += 4)
						if (fs->in.w[i + 2] == 3)
							z.n[s][fs->in.w[i + 3]] = fs->in.w[i + 1] >= DRAW ? bits(fs->in.w[i + 1] == DRAW ? -1 : 0) : s ? z.n[0][fs->in.w[i + 3]] : keep[fs->in.w[i + 3]];
					z.n[s][3] = bits(1);
					for (u32 i = 0; i < fs->scaled.n; i += 4)
						if (fs->scaled.w[i] == 0) {
							struct cmem m = { .na = 0 }; struct env e = { &m, { 0 }, 0, 0, 0, 0, 0, 0 }; struct num a;

							eval(fs, fs->scaled.w[i + 2], &e, &a); d = d * flt(fs->scaled.w[i + 1]) + flt(a.v);
						}
					z.n[s][0] = bits(d);
				}
				p = &z;
			} else if (off) {
				moved = *p; p = &moved;
				for (int i = 0; i < p->nv; i++)
					moved.x[i] -= 16 * b[0], moved.y[i] -= 16 * b[1];
			}
			record(fs, p, w, y + (j << big)); memcpy((char *)t->map + ra + j * (128 << big), w, 128 << big);
#define NUMBER(g, s) (ra + j * (128 << big) + 4 * ((g) > 11 ? 20 + 16 * (s) + (g) : !(s) ? (g) : (g) == 11 ? 29 : 17 + (g)))
			for (u32 i = 0; i < fs->in.n && p != &z && !r; i += 4)
				if (fs->in.w[i + 2] == 3 && fs->in.w[i + 1] == FAR)
					for (int s = 0; s < p->nv - 2 && !r; s++)
						r = put_at(c, t, NUMBER((int)fs->in.w[i + 3], s), (struct num){ fa + 4 * p->far[s], t, TINYGPU_RELOC_HALF });
			for (int i = 0; i < p->na && !r; i++)				/* addresses among the numbers */
				for (int s = 0; s < p->nv - 2 && !r; s++) {
					int g = p->adr_n[i]; struct num a = p->adr[i];

					a.v += a.bo == c->frame ? off : 0; r = put_at(c, t, NUMBER(g, s), a);
				}
		}
		u32 clear = c->clear; struct num h[TINYGPU_P_CONST] = { N(TINYGPU_CMD_PASS | TINYGPU_P_WORDS << 16), N((big ? TINYGPU_PASS_RECORDS_64 : 0) | (fs->pixel_y ? TINYGPU_PASS_PIXEL_Y : 0) | (fs->neighbours && c->ws->more & TG_MORE_NEIGHBOURS ? TINYGPU_PASS_NEIGHBOURS : 0)), AT(&fs->code, 0), AT(c->frame, c->off + off), AT(t, ra), AT(t, ya), N(n), N(clear), N(0), N(0x66), N((u32)b[2] | (u32)b[3] << 16) };
		for (int j = 0; j < TINYGPU_P_CONST && !r; j++)
			r = put(c, h[j]);
		for (int j = 0; j < 16 && !r; j++) {
			struct num a = q->slot[j];

			a.v += a.bo == c->frame ? off : 0; r = put(c, a);
		}
		c->st.passes++; c->st.kept += q->restore; c->st.pairs += n; c->st.tiles += b[2] / 64 * (b[3] / 32);
	}
	return r ? r : send(c);
}

void tg_part(struct tg_ctx *c, int how) { c->part = how; }

int tg_prepare(struct tg_ctx *c)
{
	int r = 0;

	memset(&c->st, 0, sizeof c->st); c->st.draws = c->nd; c->st.box[2] = c->w; c->st.box[3] = c->h; c->off = 0;
	if (c->nd)
		r = vertices(c);
	if (c->nd && !r && c->part && !c->cleared)
		r = part(c);
	c->ready = 1; return r;
}

int tg_flush(struct tg_ctx *c)
{
	int r = 0, w = c->w, h = c->h;

	if (!c->ready)
		r = tg_prepare(c);
	if (c->nd && !r) {
		r = triangles(c); r = r ? r : passes(c);
	}
	c->nc = c->nr = c->nr2 = c->nb = 0; c->off = 0; tg_size(c, w, h); forget(c); return r;
}
