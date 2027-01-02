// SPDX-License-Identifier: MIT
/* see tg_draw.h */
#include <errno.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "../common/tg_waits.h"
#include "tg_draw.h"

enum { W = 640, H = 480, MAXN = 28, MAXV = 76, GUARD = 64, LAUNCH = 992, DRAW = 4096, DEST = 152, UBO = 256, FAR = DRAW + 64 };
#define NOLINES 0x80007FFFu
#define ROUND(x, n) (((x) + (n) - 1) / (n) * (n))
static u32 bits(float f) { u32 u; memcpy(&u, &f, 4); return u; }
static float flt(u32 u) { float f; memcpy(&f, &u, 4); return f; }

/* ---- shaders */
struct tg_shader { u32 *file, stage, pixel_y, neighbours, record, frame, numbers, wants_consts; struct { const u32 *w; u32 n; } prog, data, in, out, slot, derived, scaled, desc, form; struct tg_bo code, deep; u32 data_at; };	/* deep: the same program, but its colour is its depth (made when it is needed: deeper()) */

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
	struct tg_state s; u32 first, n, nt; int mode; uint16_t *idx; u32 consts_at, out_at;		/* nt triangles as mode says; idx: the vertices' numbers from first on, or NULL: one behind the other */
};
/* A polygon is written once, as the GPU's record, into the buffer that the GPU reads. What later ones want to know of it is here, small: this CPU takes longer to fetch a line than to work out what is in it */
struct pair { int16_t x0, y0, x1, y1; uint16_t pass, nv; u32 rec; };				/* the box around it, 12.4; rec: where its record is */
struct lump { int16_t x0, y0, x1, y1; int top; };						/* 32 of them in a row: a box around all, the highest pass */
struct adr { u32 pair; int word; struct num a; };						/* an address among a record's numbers; mode & FARS: behind the records, a is where in far */
struct pass { const struct tg_shader *fs; struct num slot[16]; u32 n, from, at, y, j, adr, nadr; int depth, restore, plain, apart, x0, y0, x1, y1; };	/* records from byte from on, one behind the other, or (apart) others between them; adr: those of its first polygon; plain: no program of it looks at the picture (only with TG_MORE_GROUPS) */
enum { LUMP = 32, FARS = 0x100 };
/* what all polygons of a draw call have in common, for the program it has in the first pass or the one for the others */
struct chosen { u32 draw; int ok, level[4], pass, nfix, fix_n[MAXN], na, adr_n[4], nfar, far_n[MAXN]; const struct tg_shader *fs; struct num slot[16], adr[4]; u32 fix[MAXN]; float add[MAXN]; struct cmem m; };	/* pass: one with the same slots, or -1; fix: numbers that are the same for every triangle */

struct tg_ctx {
	struct tg_winsys *ws; const struct tg_bo *frame; int cleared; u32 clear;
	int w, h, fw, fh, part, ready; u32 off; struct draw *d;	/* off: where in the frame what is drawn begins */
	 u32 nd, md; struct pair *p; u32 np, mp; struct pass *ps; u32 nps, mps; struct lump *lu; u32 nlu, mlu; struct adr *ad; u32 nad, mad; u32 at; int open; struct chosen ch[2];	/* at: how much of tmp[1] is full; open: the pass that the last record belongs to */
	struct tg_bo tmp[4]; struct tg_stats st; u32 keep_at, keep_n;				/* tmp[2], [3]: the program that gives depths back, the picture of depths; keep_at: the records of those passes */
	u32 *far, nfar, mfar;									/* flat inputs that have no room among a triangle's numbers: they go behind the records */
	u32 *cmds, nc, mc; struct drm_tinygpu_reloc *rel, *rel2; u32 nr, mr, nr2, mr2; const struct tg_bo **bos; u32 nb, mb;		/* rel2: those in buffers (they come behind the others) */
};
#define GROW(p, n, m) ((n) < (m) ? 0 : !(p = realloc(p, sizeof *(p) * ((m) = 2 * (m) + 64))))

const struct tg_stats *tg_stats(const struct tg_ctx *c) { return &c->st; }
struct tg_ctx *tg_create(struct tg_winsys *ws) { struct tg_ctx *c = calloc(1, sizeof *c); if (c) c->ws = ws, c->open = -1; return c; }

static void drop(struct tg_ctx *c, struct tg_bo *b) { if (b->handle) c->ws->destroy(c->ws, b); memset(b, 0, sizeof *b); }

static void forget(struct tg_ctx *c) { for (u32 k = 0; k < c->nd; k++) free(c->d[k].idx); c->nd = c->np = c->nps = c->nfar = c->nlu = c->nad = c->at = 0; c->open = -1; c->ch[0].ok = c->ch[1].ok = 0; c->cleared = c->ready = 0; c->part = 0; }

void tg_destroy(struct tg_ctx *c)
{
	forget(c); c->ws->finish(c->ws); for (int k = 0; k < 4; k++) drop(c, c->tmp + k);
	free(c->d); free(c->p); free(c->lu); free(c->ad); free(c->ps); free(c->cmds); free(c->rel); free(c->rel2); free(c->bos); free(c->far); free(c);
}

static int part_of_c(u32 op) { return op == 1 || op == 2 || op == 3 || op == 5 ? 1 : op == 4 ? 2 : 0; }	/* (words behind it in a formula) */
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
	if (s->numbers > MAXN || s->scaled.n > 4 * MAXN || s->in.n > 4 * 2 * MAXV || s->slot.n > 16 || !s->prog.n || s->prog.n > (c->ws->more & TG_MORE_LONG ? 2048 : 1024))	/* (two words an instruction) */
		goto bad;
	for (u32 j = 0; j < s->slot.n; j++)						/* does it read the constant memory itself? */
		for (const u32 *q = s->form.w + s->slot.w[j]; s->slot.w[j] < s->form.n && q < s->form.w + s->form.n && *q != 0x100; q += 1 + part_of_c(*q))
			s->wants_consts |= *q == 6;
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
void tg_shader_free(struct tg_ctx *c, struct tg_shader *s) { if (s) { c->ws->finish(c->ws); drop(c, &s->code); drop(c, &s->deep); free(s->file); free(s); } }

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
	u32 nt = count < 3 ? 0 : mode == TG_TRIANGLES ? count / 3 : count - 2, lo = 0, hi; struct draw *d; uint16_t *idx = 0;

	if (!s->vs || !s->fs || s->vs->stage != 0 || s->fs->stage != 1 || mode < 0 || mode > TG_TRIANGLE_FAN || (s->blend && !s->fs_blend) || !c->frame)
		return -EINVAL;
	if (!nt)
		return 0;
	count = mode == TG_TRIANGLES ? 3 * nt : nt + 2; hi = count - 1;
	if (GROW(c->d, c->nd, c->md) || (index && !(idx = malloc(2 * count))))
		return -ENOMEM;
	if (index) {
		lo = hi = index[first];
		for (u32 k = 0; k < count; k++) {
			u32 x = index[first + k];
			lo = x < lo ? x : lo; hi = x > hi ? x : hi;
		}
		for (u32 k = 0; k < count; k++)
			idx[k] = index[first + k] - lo;
	}
	d = c->d + c->nd++; d->s = *s; d->first = index ? lo : first; d->n = hi - lo + 1; d->nt = nt; d->mode = mode; d->idx = idx; return 0;
}
/* the three vertices of triangle t */
static inline void three(const struct draw *d, u32 t, u32 *v)
{
	if (d->mode == TG_TRIANGLES)
		v[0] = 3 * t, v[1] = v[0] + 1, v[2] = v[0] + 2;
	else if (d->mode == TG_TRIANGLE_FAN)
		v[0] = 0, v[1] = t + 1, v[2] = t + 2;
	else
		v[0] = t + (t & 1), v[1] = t + !(t & 1), v[2] = t + 2;
	if (d->idx)
		v[0] = d->idx[v[0]], v[1] = d->idx[v[1]], v[2] = d->idx[v[2]];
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

		d->consts_at = at; at += d->s.vs->wants_consts ? 1024 : 0; d->out_at = at = ROUND(at, 32); at += ROUND(d->s.vs->record * ROUND(d->n, 32), 32);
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
		if (s->wants_consts)
			memcpy((char *)t->map + d->consts_at, m.w, 1024);
		for (u32 j = 0; j < m.na && !r && s->wants_consts; j++)
			r = put_at(c, t, d->consts_at + m.at[j], m.a[j]);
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
struct corner { u32 ix; float p[4], rw, z, px, py; int x, y, out, flat; const float *a; };	/* .. and what every polygon that has this corner asks for: 1 / w; x, y: 12.4; out: which sides of the box it is beyond; px, py: p[0] / w, p[1] / w, if flat is 1; a: what the vertex shader wrote */
static inline int nearest(float f)							/* lrintf() */
{
#if defined(__riscv_flen)
	int r; __asm__("fcvt.w.s %0, %1" : "=r"(r) : "f"(f)); return r;
#else
	return lrintf(f);
#endif
}
static inline void project(struct corner *o) { o->rw = 1 / o->p[3]; o->x = nearest(16 * o->p[0] * o->rw); o->y = nearest(16 * o->p[1] * o->rw); o->z = o->p[2] * o->rw; o->flat = 0; }
#define ATTR(v, i) (map[i] < 0 ? 0 : (v)->a[map[i]])					/* input i of the pixel shader there */

static inline float side(const float *p, int k, const float *box)			/* >= 0: inside */
{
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
/* the same for a polygon that is in the list: its corners are in its record */
static int overlap(const struct tg_ctx *c, const struct pair *o, const int *x, const int *y, int nv)
{
	const u32 *q = (const u32 *)((const char *)c->tmp[1].map + o->rec) + 13; int u[4], v[4];

	for (int j = 0; j < o->nv; j++)
		u[j] = (int16_t)q[j], v[j] = (int)q[j] >> 16;
	return !apart(u, v, o->nv, x, y, nv) && !apart(x, y, nv, u, v, o->nv);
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

/* Number g of triangle s of a record is this word of it */
static inline int word(int g, int s) { return g > 11 ? 20 + 16 * s + g : !s ? g : g == 11 ? 29 : 17 + g; }

/* room for so many bytes in the buffer of the records, which nobody reads now (vertices() has waited) */
static int need(struct tg_ctx *c, u32 size)
{
	struct tg_bo b, *t = c->tmp + 1; int r;

	if (size <= t->size)
		return 0;
	if ((r = c->ws->create(c->ws, size * 3 / 2, 0, &b)))
		return r;
	if (c->at)
		memcpy(b.map, t->map, c->at);
	drop(c, t); *t = b; return 0;
}

/* the numbers of the triangle v[0 .. 2] for the pixel program: planes from its first corner, steps for 1/16 pixel */
static int numbers(struct tg_ctx *c, const struct chosen *h, const struct corner *const v[3], const int *map, const float *z, u32 *rec, int t)
{
	const struct tg_shader *fs = h->fs; union { float f[MAXN + 3]; u32 u[MAXN + 3]; } o; float *n = o.f; const int top = fs->numbers > 12 ? 28 : 12;
	const float X1 = v[1]->x - v[0]->x, X2 = v[2]->x - v[0]->x, Y1 = v[1]->y - v[0]->y, Y2 = v[2]->y - v[0]->y, area = X1 * Y2 - X2 * Y1, k = 1 / area, *const rw = (const float[3]){ v[0]->rw, v[1]->rw, v[2]->rw }; float far[MAXV + 1]; u32 nf = 0;
#define PLANE(at, a0, a1, a2) do { const float q0 = (a0), d1 = (a1) - q0, d2 = (a2) - q0; n[at] = q0; n[(at) + 1] = (d1 * Y2 - d2 * Y1) * k; n[(at) + 2] = (d2 * X1 - d1 * X2) * k; } while (0)

	for (int j = 6; j < top; j++)
		n[j] = 0;
	PLANE(0, z[0], z[1], z[2]); PLANE(3, rw[0], rw[1], rw[2]);
	for (u32 j = 0, a = 0; j < fs->in.n; j += 4) {
		const u32 *q = fs->in.w + j; u32 at = q[3];

		if (q[2] == 3)
			continue;
		if (q[2] == 4)
			far[at] = ATTR(v[0], a), nf++;
		else if (q[2] == 2)
			n[at] = ATTR(v[0], a);
		else if (map[a] < 0)
			n[at] = n[at + 1] = n[at + 2] = 0;
		else if (q[2] == 1)
			PLANE(at, v[0]->a[map[a]], v[1]->a[map[a]], v[2]->a[map[a]]);
		else
			PLANE(at, v[0]->a[map[a]] * rw[0], v[1]->a[map[a]] * rw[1], v[2]->a[map[a]] * rw[2]);
		a++;
	}
	for (u32 j = 0; j < fs->scaled.n; j += 4) {
		const u32 *q = fs->scaled.w + j; const float f = flt(q[1]), a = h->add[j / 4];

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
	}
	if (fs->derived.n) {
		struct env e = { &h->m, { 0 }, 0, 0, 0, 0, 0, o.u };

		for (u32 j = 0; j < fs->derived.n; j += 2) {
			struct num b;

			if (eval(fs, fs->derived.w[j + 1], &e, &b) || b.bo)
				return -EINVAL;
			b = c_get(&h->m, b.v); if (b.bo) return -EINVAL;
			o.u[fs->derived.w[j]] = b.v;
		}
	}
	for (int j = 0; j < h->nfix; j++)
		o.u[h->fix_n[j]] = h->fix[j];
	if (!t)
		for (int g = 0; g < 12; g++)
			rec[g] = o.u[g];
	else {
		for (int g = 0; g < 11; g++)
			rec[17 + g] = o.u[g];
		rec[29] = o.u[11];
	}
	for (int g = 12; g < top; g++)
		rec[20 + 16 * t + g] = o.u[g];
	for (int j = 0; j < h->na + h->nfar; j++) {					/* addresses among them */
		if (GROW(c->ad, c->nad, c->mad))
			return -ENOMEM;
		c->ad[c->nad++] = (struct adr){ c->np, word(j < h->na ? h->adr_n[j] : h->far_n[j - h->na], t), j < h->na ? h->adr[j] : (struct num){ 4 * (c->nfar - nf), c->tmp + 1, TINYGPU_RELOC_HALF | FARS } };
	}
	return 0;
}

static struct pass *new_pass(struct tg_ctx *c, const struct tg_shader *fs, const struct num *slot, int depth)
{
	struct pass *q;

	if (c->nps == 65535 || GROW(c->ps, c->nps, c->mps))
		return 0;
	q = c->ps + c->nps++; memset(q, 0, sizeof *q); q->x0 = q->y0 = 1 << 30; q->fs = fs; memcpy(q->slot, slot, sizeof q->slot); q->depth = depth;
	return q;
}

/* the program for a polygon, its constants and what is in c[16] .. */
static int choose(struct tg_ctx *c, u32 dn, int blend, int later, const int *level, struct chosen *h)
{
	const struct draw *d = c->d + dn; const struct tg_shader *f = blend || later ? d->s.fs_blend : d->s.fs; struct env e = { &h->m, { 0 }, 0, &f->code, 0, 0, 0, 0 }; int r = 0; struct num b;

	if (h->ok && h->draw == dn && !memcmp(h->level, level, sizeof h->level))
		return 0;
	h->ok = 0;
	if (!f)
		return -EINVAL;
	consts(c, d, f, blend, level, &h->m); memset(h->slot, 0, sizeof h->slot);
	for (u32 j = 0; j < f->slot.n && !r; j++)
		r = eval(f, f->slot.w[j], &e, h->slot + j);
	e.cbo = 0;
	for (u32 j = 0; j < f->scaled.n && !r; j += 4) {
		if (eval(f, f->scaled.w[j + 2], &e, &b) || b.bo)
			r = -EINVAL;
		h->add[j / 4] = flt(b.v);
	}
	h->nfix = h->na = h->nfar = 0;
	for (u32 j = 0; j < f->in.n && !r; j += 4) {
		const u32 *q = f->in.w + j;

		if (q[2] != 3)
			continue;
		b = c_get(&h->m, q[1]);
		if (h->nfix == MAXN || (b.bo && h->na == 4))
			return -EINVAL;
		if (b.bo)
			h->adr[h->na] = b, h->adr_n[h->na++] = q[3];
		if (q[1] == FAR)
			h->far_n[h->nfar++] = q[3];
		h->fix_n[h->nfix] = q[3]; h->fix[h->nfix++] = b.bo ? 0 : b.v;
	}
	h->fs = f; h->draw = dn; memcpy(h->level, level, sizeof h->level); h->pass = -1; h->ok = !r; return r;
}

static int fits(const struct tg_ctx *c, int k, const struct chosen *h, int depth) { const struct pass *q = c->ps + k; return q->fs == h->fs && q->depth == depth && q->n < 4000 && (h->pass == k || same(q->slot, h->slot, 16)); }

/* one polygon of three or four corners goes into the last pass, or a new one */
static int add(struct tg_ctx *c, u32 dn, const struct corner *const *v, const int *map, int nv)
{
	const struct draw *d = c->d + dn; int blend = d->s.blend && !(d->s.src == TG_ONE && d->s.dst == TG_ZERO), later, level[4] = { 0 }, r, nt = nv - 2, n0, x[4], y[4], bx[4]; float z[4], zmin = 1; struct pass *q; struct chosen *h = 0; int64_t A[2] = { 0, 0 };

	for (int t = 0; t < nt; t++)
		A[t] = (int64_t)(v[t + 1]->x - v[0]->x) * (v[t + 2]->y - v[0]->y) - (int64_t)(v[t + 2]->x - v[0]->x) * (v[t + 1]->y - v[0]->y);
	if (nt == 2 && !A[1])								/* (a corner that fell onto an edge) */
		nt = 1, nv = 3;
	else if (nt == 2 && !A[0]) {
		const struct corner *const w[3] = { v[0], v[2], v[3] }; return add(c, dn, w, map, 3);
	}
	if (!A[0])
		return 0;
	bx[0] = bx[2] = v[0]->x; bx[1] = bx[3] = v[0]->y;
	for (int j = 0; j < nv; j++) {
		x[j] = v[j]->x; y[j] = v[j]->y; z[j] = v[j]->z;
		bx[0] = x[j] < bx[0] ? x[j] : bx[0]; bx[2] = x[j] > bx[2] ? x[j] : bx[2]; bx[1] = y[j] < bx[1] ? y[j] : bx[1]; bx[3] = y[j] > bx[3] ? y[j] : bx[3];
	}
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
		g = fabsf((ATTR(v[1], u) - ATTR(v[0], u)) * (ATTR(v[2], w) - ATTR(v[0], w)) - (ATTR(v[2], u) - ATTR(v[0], u)) * (ATTR(v[1], w) - ATTR(v[0], w))) * t->w * t->h * 256 / fabsf((float)A[0]);
		level[n0] = g > 1 ? (int)(.5f * log2f(g) + .5f) : 0;
		level[n0] = level[n0] < (int)t->levels ? level[n0] : (int)t->levels - 1;
	}

	/* Which pass. One that has the same program and constants and is not before anything that lies under the polygon; behind it if the polygon wants to know the colour there, or if the depth would
	 * not tell which is nearer. The first pass may begin with a cleared picture and then has the plain program; it can not blend */
	int lo = 0, at = -1, last = c->nps - 1; const int plain = !blend && c->ws->more & TG_MORE_GROUPS;	/* (the circuit keeps the picture then: no pass needs the other program for that, nor its last polygon) */

	if (!c->nps && blend && c->cleared) {
		struct num none[16] = { { 0 } };

		if (!new_pass(c, d->s.fs, none, 0))
			return -ENOMEM;
		c->ps[0].plain = !!(c->ws->more & TG_MORE_GROUPS);
		last = 0;
	}
	later = 1;
	for (int turn = 0; turn < 2 && at < 0; turn++) {				/* first with the plain program (only the first pass can have it), then with the other */
		later = !plain && (!c->cleared || turn);
		if (turn && (plain || !c->cleared))
			break;
		if (!later && !plain && (blend || last > 0 || (last == 0 && !c->ps[0].n)))
			continue;
		h = c->ch + later;
		if ((r = choose(c, dn, blend, later, level, h)))
			return r;
		if (last < 0) {
			at = 0;
		} else if (!blend && fits(c, last, h, d->s.depth_test)) {
			at = last;							/* (always right; a mesh does not need to look at all that was drawn before) */
		} else if (later || plain) {
			for (u32 k = c->nlu; k-- > 0 && lo <= last;) {
				const struct lump *l = c->lu + k; u32 j = (k + 1) * LUMP < c->np ? (k + 1) * LUMP : c->np;

				if (l->top + 1 <= lo || l->x1 <= bx[0] || bx[2] <= l->x0 || l->y1 <= bx[1] || bx[3] <= l->y0)
					continue;
				while (j-- > k * LUMP && lo <= last) {
					const struct pair *o = c->p + j; int after;

					if (o->x1 <= bx[0] || bx[2] <= o->x0 || o->y1 <= bx[1] || bx[3] <= o->y0)
						continue;
					after = o->pass + (blend || d->s.depth_test != c->ps[o->pass].depth);
					if (after > lo && overlap(c, o, x, y, nv))
						lo = after;
				}
			}
			for (int j = lo > 1 || !c->cleared || plain ? lo : 1; j <= last && at < 0; j++)
				if (fits(c, j, h, d->s.depth_test))
					at = j;
			at = at < 0 ? last + 1 : at;
		}
	}
	if (at > last) {
		if (!new_pass(c, h->fs, h->slot, d->s.depth_test))
			return -ENOMEM;
		c->ps[at].restore = later; c->ps[at].plain = plain;
	}
	h->pass = at; q = c->ps + at;
	/* without a depth test: each draw call nearer than the last one, and in one that overlaps itself each polygon */
	if (!d->s.depth_test)
		for (int j = 0; j < nv; j++)
			z[j] = (65000 - 8 * (q->n + 1)) / 65535.f;
	for (int j = 0; j < nv; j++)
		zmin = z[j] < zmin ? z[j] : zmin;

	const u32 size = h->fs->numbers > 12 ? 256 : 128; u32 *w;
	if (c->open != at) {								/* (behind the last record of a pass there is room for one more: passes()) */
		c->at = ROUND(c->at + (c->open < 0 ? 0 : 256), 256); q->apart = q->n > 0; c->open = at;
		if (!q->n)
			q->from = c->at, q->adr = c->nad;
	}
	if (GROW(c->p, c->np, c->mp) || GROW(c->lu, c->nlu, c->mlu) || need(c, c->at + size))
		return -ENOMEM;
	w = (u32 *)((char *)c->tmp[1].map + c->at);
	for (int t = 0; t < nt; t++) {
		const struct corner *const e[3] = { v[0], v[t + 1], v[t + 2] }; const float zz[3] = { z[0], z[t + 1], z[t + 2] };

		if ((r = numbers(c, h, e, map, zz, w, t)))
			return r;
	}
	if (nt == 1) {
		for (int j = 17; j < 28; j++)
			w[j] = 0;
		w[29] = 0;
		if (size > 128)
			memset(w + 48, 0, 64);
	}
	w[12] = (((u32)(int)(65535 * zmin) - 2 - 32768) & 0xffff) | (u32)(A[0] < 0) << 31 | (u32)(nt == 2 && A[1] < 0) << 30; w[28] = w[30] = w[31] = 0;
	for (int k = 0; k < 4; k++)
		w[13 + k] = (x[k < nv ? k : 0] & 0xffff) | (u32)y[k < nv ? k : 0] << 16;
	if (!q->n)
		q->nadr = c->nad - q->adr;
	if (c->np % LUMP == 0)
		c->lu[c->nlu++] = (struct lump){ bx[0], bx[1], bx[2], bx[3], at };
	struct lump *l = c->lu + c->nlu - 1;
	l->x0 = bx[0] < l->x0 ? bx[0] : l->x0; l->y0 = bx[1] < l->y0 ? bx[1] : l->y0; l->x1 = bx[2] > l->x1 ? bx[2] : l->x1; l->y1 = bx[3] > l->y1 ? bx[3] : l->y1; l->top = at > l->top ? at : l->top;
	q->x0 = bx[0] < q->x0 ? bx[0] : q->x0; q->y0 = bx[1] < q->y0 ? bx[1] : q->y0; q->x1 = bx[2] > q->x1 ? bx[2] : q->x1; q->y1 = bx[3] > q->y1 ? bx[3] : q->y1;
	c->p[c->np++] = (struct pair){ bx[0], bx[1], bx[2], bx[3], at, nv, c->at }; c->at += size; q->n++; c->st.triangles += nt; return 0;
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
		const u32 nv = d->mode == TG_TRIANGLES ? 3 * d->nt : d->nt + 2;
		for (u32 t = 0; t < nv && !behind; t++) {
			if (d->idx && t > 2 && (d->idx[t] == d->idx[t - 1] || d->idx[t] == d->idx[t - 2] || d->idx[t] == d->idx[t - 3]))
				continue;							/* (seen) */
			const float *q = (const float *)(out + vs->record * (d->idx ? d->idx[t] : t)); float r = 1 / q[pw[3]], x = vp[0] + (q[pw[0]] * r + 1) * vp[2] / 2, y = c->h - vp[1] - (q[pw[1]] * r + 1) * vp[3] / 2;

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

static inline void corner(const struct tg_ctx *c, const struct draw *d, const float *q, const int *pw, const float *box, struct corner *o)
{
	const float *vp = d->s.viewport, w = q[pw[3]], zn = d->s.depth_range[0], zf = d->s.depth_range[1]; float *p = o->p; int out = 0;

	p[0] = w * (vp[0] + vp[2] / 2) + q[pw[0]] * vp[2] / 2; p[1] = w * (c->h - vp[1] - vp[3] / 2) - q[pw[1]] * vp[3] / 2; p[2] = q[pw[2]]; p[3] = w; o->a = q;
	for (int s = 0; s < 7; s++)
		out |= !(side(p, s, box) >= 0) << s;
	o->out = out;
	if (out)
		return;
	p[2] = (w * (zn + zf) + p[2] * (zf - zn)) * .5f * (65532 / 65535.f);		/* depth: -w .. w to the range */
	p[2] = p[2] > 0 ? p[2] : 0; project(o);
}

static int triangles(struct tg_ctx *c)
{
	enum { KEPT = 128 }; int r = 0; static const int straight[MAXV] = { 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75 };
	struct corner kept[KEPT + 6]; u32 guess = 0;						/* the last corners, by their number; behind them room for some that have no place there */

	for (u32 k = 0; k < c->nd; k++)
		guess += c->d[k].nt * ((c->d[k].s.fs_blend ? c->d[k].s.fs_blend : c->d[k].s.fs)->numbers > 12 ? 128 : 64) + 512;
	r = need(c, guess);
	for (u32 k = 0; k < c->nd && !r; k++) {
		const struct draw *d = c->d + k; const struct tg_shader *vs = d->s.vs, *fs = d->s.fs; const float *vp = d->s.viewport; int pw[4] = { -1, -1, -1, -1 }, map[MAXV], na = 0, flat[MAXV], nflat = 0; const char *out = (const char *)c->tmp[0].map + d->out_at;
		/* what may be drawn: viewport, scissor, frame. Where that ends with the frame there is room behind it: fewer triangles to cut */
		float box[6] = { 0, 0, 0, 0, -1, 1 };					/* (depth: OpenGL's: -w .. w) */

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
				map[na] = -1;
				for (u32 q = 0; q < vs->out.n; q += 3)
					if (vs->out.w[q] == fs->in.w[j] && vs->out.w[q + 1] == fs->in.w[j + 1])
						map[na] = vs->out.w[q + 2];
				if (fs->in.w[j + 2] == 2 || fs->in.w[j + 2] == 4)
					flat[nflat++] = na;
				na++;
			}
		if (pw[0] < 0 || pw[1] < 0 || pw[2] < 0 || pw[3] < 0)
			return -EINVAL;
		for (int j = 0; j < KEPT + 6; j++)
			kept[j].ix = ~0u;
		struct corner *quad[4]; int nq = 0, side_ = 0;					/* the triangle before, waiting for one that makes it a quadrilateral; side_: which of the two rooms behind kept it does not use */
#define EMIT() do { if (nq) { r = add(c, k, (const struct corner *const *)quad, map, nq); nq = 0; } } while (0)
		u32 last[3] = { 0 };
		for (u32 t = 0; t < d->nt && !r; t++) {
			u32 ix[3]; struct corner *w[3]; float a;

			three(d, t, ix);
			for (int j = 0; j < 3; j++) {
				struct corner *o = kept + ix[j] % KEPT;

				if (o->ix != ix[j]) {
					if ((nq && (o == quad[0] || o == quad[1] || o == quad[2])) || (j && o == w[0]) || (j > 1 && o == w[1]))
						o = kept + KEPT + 3 * side_ + j;
					o->ix = ix[j]; corner(c, d, (const float *)(out + vs->record * ix[j]), pw, box, o);
				}
				w[j] = o;
			}
			if (w[0]->out | w[1]->out | w[2]->out) {				/* to be cut */
				struct vtx v[2][12]; int n = 3, in = 0; struct corner e[12];

				for (int j = 0; j < 3; j++) {
					const float *q = w[j]->a; struct vtx *o = v[0] + j; float h = q[pw[3]];

					o->p[0] = h * (vp[0] + vp[2] / 2) + q[pw[0]] * vp[2] / 2; o->p[1] = h * (c->h - vp[1] - vp[3] / 2) - q[pw[1]] * vp[3] / 2; o->p[2] = q[pw[2]]; o->p[3] = h;
					for (int i = 0; i < na; i++)
						o->a[i] = ATTR(w[j], i);
				}
				for (int s = 0; s < 7 && n; s++) {
					const struct vtx *a_ = v[in]; struct vtx *b = v[!in]; int m = 0, some = 0; float f[12];

					for (int j = 0; j < n; j++)
						f[j] = side(a_[j].p, s, box), some |= !(f[j] >= 0);
					if (!some)
						continue;
					for (int j = 0; j < n; j++) {
						int q = (j + 1) % n;

						if (f[j] >= 0)
							b[m++] = a_[j];
						if ((f[j] >= 0) != (f[q] >= 0)) {		/* (from the inside out, so that two triangles cut a common edge at the same place) */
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
				c->st.clipped++;
				if (n < 3)
					continue;
				a = 0;
				for (int j = 0; j < n; j++) {					/* (as in corner()) */
					struct vtx *o = v[in] + j; float h = o->p[3], zn = d->s.depth_range[0], zf = d->s.depth_range[1];

					o->p[2] = (h * (zn + zf) + o->p[2] * (zf - zn)) * .5f * (65532 / 65535.f);
					o->p[2] = o->p[2] > 0 ? o->p[2] : 0; memcpy(e[j].p, o->p, sizeof o->p); e[j].a = o->a; project(e + j);
				}
				for (int j = 1; j < n - 1; j++) {
					float x0 = e[0].p[0] * e[0].rw, y0 = e[0].p[1] * e[0].rw;
					a += (e[j].p[0] * e[j].rw - x0) * (e[j + 1].p[1] * e[j + 1].rw - y0) - (e[j + 1].p[0] * e[j + 1].rw - x0) * (e[j].p[1] * e[j].rw - y0);
				}
				if (d->s.cull && (d->s.cull == TG_CULL_FRONT) == ((a < 0) != !!d->s.front_cw)) {
					c->st.culled++; continue;
				}
				EMIT();
				for (int i = 0; i < nflat; i++)				/* (flat: the triangle's first corner, which may be cut off) */
					v[in][0].a[flat[i]] = v[0][0].a[flat[i]];
				for (int j = 1; j + 1 < n && !r; j += 2) {
					const struct corner *const f[4] = { e, e + j, e + j + 1, e + j + 2 };

					r = add(c, k, f, straight, j + 2 < n ? 4 : 3);
				}
				continue;
			}
			/* (y goes down here: counter-clockwise is a < 0) */
			if (d->s.cull) {
				float x0 = w[0]->p[0] * w[0]->rw, y0 = w[0]->p[1] * w[0]->rw;

				a = (w[1]->p[0] * w[1]->rw - x0) * (w[2]->p[1] * w[2]->rw - y0) - (w[2]->p[0] * w[2]->rw - x0) * (w[1]->p[1] * w[1]->rw - y0);
				if ((d->s.cull == TG_CULL_FRONT) == ((a < 0) != !!d->s.front_cw)) {
					c->st.culled++; continue;
				}
			}
			if (nq == 3) {								/* two whole triangles with a common edge: (v0, v1, v2), (v0, v2, v3) */
				int i, j = 0, ok = 0;

				for (i = 0; i < 3 && !ok; i++)
					for (j = 0; j < 3 && !ok; j++)
						ok = last[i] == ix[j] && last[(i + 2) % 3] == ix[(j + 1) % 3] && ix[(j + 2) % 3] != last[(i + 1) % 3];
				if (ok) {
					struct corner *q[4]; i--, j--;
					q[0] = quad[i]; q[1] = quad[(i + 1) % 3]; q[2] = quad[(i + 2) % 3]; q[3] = w[(j + 2) % 3];
					/* (flat inputs are the first corner's: only where both have the same) */
					for (int g = 0; g < nflat; g++) {
						float f = ATTR(quad[0], flat[g]);
						ok &= f == ATTR(w[0], flat[g]) && f == ATTR(q[0], flat[g]);
					}
					int sx = ok;						/* and only a convex one */
					float s0 = 0;
					for (int g = 0; g < 4 && ok; g++)
						if (!q[g]->flat)
							q[g]->px = q[g]->p[0] / q[g]->p[3], q[g]->py = q[g]->p[1] / q[g]->p[3], q[g]->flat = 1;
					for (int g = 0; g < 4 && sx; g++) {
						const struct corner *A = q[g], *B = q[(g + 1) % 4], *C = q[(g + 2) % 4]; float s = (B->px - A->px) * (C->py - B->py) - (C->px - B->px) * (B->py - A->py);
						sx = s != 0 && (!g || (s > 0) == (s0 > 0)); s0 = s;
					}
					if (ok && sx) {
						memcpy(quad, q, sizeof q); nq = 4; EMIT(); continue;
					}
				}
			}
			EMIT();
			nq = 3; memcpy(quad, w, sizeof w); memcpy(last, ix, sizeof last); side_ ^= 1;
		}
		if (!r)
			EMIT();
	}
	return r;
}

/* ---- the passes */
/* the word of the table of rows for a box */
static inline u32 rows(int lx, int ly, int hx, int hy) { return (u32)((hy - 8) & 0xfc00) << 16 | (u32)((hx - 8) & 0xfc00) << 10 | (ly & 0xfc00) | (lx & 0xfc00) >> 6; }

/* the tiles that a pass draws in: x, y, width, height. Only if the whole need not be written (tg_part), and the first pass writes a cleared picture */
static void tiles(const struct tg_ctx *c, int k, int *b)
{
	const struct pass *q = c->ps + k; int hx, hy;

	b[0] = b[1] = 0; b[2] = c->fw; b[3] = c->fh;
	if (!c->part || (c->cleared && !k) || !q->n)
		return;
	if (c->part > 1) {									/* (planes begin at a corner of their triangle: only corners and the frame move) */
		b[0] = q->x0 > 0 ? q->x0 >> 4 & ~63 : 0; b[1] = q->y0 > 0 ? q->y0 >> 4 & ~31 : 0;
	}
	hx = q->x1 > 0 ? q->x1 : 0; hy = q->y1 > 0 ? q->y1 : 0; hx = ROUND((hx + 15) >> 4, 64); hy = ROUND((hy + 15) >> 4, 32); hx = hx < c->fw ? hx : c->fw; hy = hy < c->fh ? hy : c->fh;
	if (hx <= b[0] || hy <= b[1])								/* (outside: one tile, which stays as it is) */
		b[0] = b[1] = 0, hx = 64, hy = 32;
	b[2] = hx - b[0]; b[3] = hy - b[1];
}

/* the record that comes after all in a pass that goes on with a picture: the whole frame, the colour that is there. Last, so only where nothing was drawn. o: the pass's first one, for what is the same in all */
static void whole(const struct tg_ctx *c, const struct tg_shader *fs, const int *b, const u32 *o, u32 *w)
{
	const int W = 16 * (c->w - b[0] < b[2] ? c->w - b[0] : b[2]), H = 16 * (c->h - b[1] < b[3] ? c->h - b[1] : b[3]), X[4] = { 0, W, W, 0 }, Y[4] = { 0, 0, H, H }; const float zmin = 65530 / 65535.f;

	memset(w, 0, fs->numbers > 12 ? 256 : 128);
	for (int s = 0; s < 2; s++) {
		float d = zmin;

		for (u32 i = 0; i < fs->in.n; i += 4)
			if (fs->in.w[i + 2] == 3)
				w[word(fs->in.w[i + 3], s)] = fs->in.w[i + 1] >= DRAW ? bits(fs->in.w[i + 1] == DRAW ? -1 : 0) : o[word(fs->in.w[i + 3], 0)];
		w[word(3, s)] = bits(1);
		for (u32 i = 0; i < fs->scaled.n; i += 4)
			if (fs->scaled.w[i] == 0) {
				struct cmem m = { .na = 0 }; struct env e = { &m, { 0 }, 0, 0, 0, 0, 0, 0 }; struct num a;

				eval(fs, fs->scaled.w[i + 2], &e, &a); d = d * flt(fs->scaled.w[i + 1]) + flt(a.v);
			}
		w[word(0, s)] = bits(d);
	}
	w[12] = ((u32)(int)(65535 * zmin) - 2 - 32768) & 0xffff;
	for (int k = 0; k < 4; k++)
		w[13 + k] = (X[k] & 0xffff) | (u32)Y[k] << 16;
}

/* the tiles of 64 x 64 that a pass reaches, as PASS wants them in a group */
static u32 reach(const struct pass *q, const int *b)
{
	const int a[4] = { q->x0, q->x1 + 15, q->y0, q->y1 + 15 }; u32 t = 0;

	for (int j = 0; j < 4; j++) {
		const int most = (b[2 + j / 2] - 1) / 64; int v = q->n ? ((a[j] >> 4) - b[j / 2]) >> 6 : 0;

		v = v < 0 ? 0 : v > most ? most : v; t |= (u32)v << (16 + 4 * j);
	}
	return t;
}

/* the commands of a pass: with this program and into this picture. off: from there to the drawing's part b of it, in bytes */
static int one(struct tg_ctx *c, const struct pass *q, const struct tg_bo *prog, struct num to, const int *b, u32 off, u32 how, u32 clear, u32 n)
{
	const struct tg_shader *fs = q->fs; const struct tg_bo *t = c->tmp + 1; int r = 0;
	const struct num h[TINYGPU_P_CONST] = { N(TINYGPU_CMD_PASS | TINYGPU_P_WORDS << 16), N(how | (fs->numbers > 12 ? TINYGPU_PASS_RECORDS_64 : 0) | (fs->pixel_y ? TINYGPU_PASS_PIXEL_Y : 0) | (fs->neighbours && c->ws->more & TG_MORE_NEIGHBOURS ? TINYGPU_PASS_NEIGHBOURS : 0)), AT(prog, 0), to, AT(t, q->at), AT(t, q->y), N(n), N(clear), N(0), N(0x66), N((u32)b[2] | (u32)b[3] << 16) };

	for (int j = 0; j < TINYGPU_P_CONST && !r; j++)
		r = put(c, h[j]);
	for (int j = 0; j < 16 && !r; j++) {
		struct num a = q->slot[j];

		a.v += a.bo == c->frame ? off : 0; r = put(c, a);
	}
	return r;
}

/* ---- Depths that outlive a group. They are written down as a picture of 16 bits (rows of 2048 bytes, like all): the passes once more, each with its program as it is, but the last instruction gives the depth for the colour.
 * It is the number that the circuit compares, so nothing is lost; what was never drawn has 0x7fff. A pass over the whole part, first in its group, gives picture and depths back */
enum { KEPT_PROG = 4096, KEPT_ROWS = 1024 };
static int kept(struct tg_ctx *c)
{
	enum { X = 2, Y = 3, A, S, C, Z }; u32 w[64]; int n = 0, r; struct tg_bo *t = c->tmp + 3, *p = c->tmp + 2;
#define RR(op, d, s, t) (w[n++] = 6u << 28 | (d) << 23 | (s) << 18 | (t) << 13 | (op) << 7, w[n++] = 0)
#define RI(op, d, s, i) (w[n++] = 6u << 28 | (d) << 23 | (s) << 18 | 1 << 12 | (op) << 7, w[n++] = (i))

	if (t->map)
		return 0;
	if (!p->map) {
		if ((r = c->ws->create(c->ws, KEPT_PROG, TINYGPU_BO_PROGRAM, p)))
			return r;
		RI(5, A, Y, 10); RI(2, S, X, ~1u); RR(0, A, A, S); RI(2, S, X, 1); RI(5, S, S, 4);		/* SHL, AND, ADD: in 16-bit words; what to shift a word by */
		RI(19, C, 0, 16); RR(0, C, C, A); RI(17, C, C, 0); RI(19, Z, 0, 17); RR(0, Z, Z, A); RI(17, Z, Z, 0);	/* LDK c[16], LD: the picture; c[17]: the depths */
		RR(6, C, C, S); RR(6, Z, Z, S); w[n++] = 0x1210 | C << 18 | Z << 13; w[n++] = 0;			/* SHR; the end: colour, depth */
		tg_waits(w, n / 2, false); memset(p->map, 0, KEPT_PROG); memcpy(p->map, w, 4 * n);
	}
#undef RR
#undef RI
	return c->ws->create(c->ws, 2048 * KEPT_ROWS, 0, t);
}

/* picture and depths as the first pass of a group of those that follow. to: the picture; its part b begins `off` bytes behind its corner */
static int load(struct tg_ctx *c, struct num to, const int *b, u32 off)
{
	const u32 at = c->keep_at + 512 * c->keep_n++; u32 *w = (u32 *)((char *)c->tmp[1].map + at), *y = w + 64; const int W = 16 * b[2], H = 16 * b[3]; struct pass q = { .n = 1, .at = at, .y = at + 256, .x1 = W + 16 * b[0], .y1 = H + 16 * b[1], .x0 = 16 * b[0], .y0 = 16 * b[1] };
	static const struct tg_shader plain = { .pixel_y = 1, .numbers = 1 };

	memset(w, 0, 512); w[12] = 0x8000; w[14] = W; w[15] = W | (u32)H << 16; w[16] = (u32)H << 16; y[0] = rows(0, 0, W, H);
	for (int j = 1; j < 64; j++)
		y[j] = NOLINES;
	q.fs = &plain; q.slot[0] = (struct num){ to.v, to.bo, TINYGPU_RELOC_HALF }; q.slot[1] = (struct num){ off, c->tmp + 3, TINYGPU_RELOC_HALF };
	return one(c, &q, c->tmp + 2, to, b, 0, TINYGPU_PASS_KEEP | TINYGPU_PASS_MORE, (u32)((b[2] - 1) / 64) << 20 | (u32)((b[3] - 1) / 64) << 28, 1);
}

/* the program whose colour is its depth */
static int deeper(struct tg_ctx *c, struct tg_shader *s)
{
	int r = s->deep.map ? 0 : c->ws->create(c->ws, 4 * s->prog.n, TINYGPU_BO_PROGRAM, &s->deep); u32 *w = s->deep.map;

	if (r)
		return r;
	memcpy(w, s->prog.w, 4 * s->prog.n);
	for (u32 j = 0; j < s->prog.n; j += 2)
		if ((w[j] & 0xf0001fe0) == 0x1200)							/* the end of a pixel */
			w[j] = (w[j] & ~(31u << 18)) | (w[j] >> 13 & 31) << 18;
	return 0;
}

/* the depths of all passes from *from to before k into the picture of depths */
static int save(struct tg_ctx *c, u32 *from, u32 k, int (*box)[4], const unsigned char *more)
{
	static const struct tg_shader none = { .numbers = 1 }; int r = kept(c); const int all[4] = { 0, 0, c->fw, c->fh };

	if (!r && !*from) {										/* the picture empty */
		const u32 at = c->keep_at + 512 * c->keep_n++; u32 *w = (u32 *)((char *)c->tmp[1].map + at); struct pass q = { .fs = &none, .at = at, .y = at + 256 };

		memset(w, 0, 256);
		for (int j = 0; j < 64; j++)
			w[64 + j] = NOLINES;
		r = one(c, &q, c->tmp + 2, AT(c->tmp + 3, 0), all, 0, 0, 0x7fff, 1);
	}
	for (u32 j = *from, e; j < k && !r; j = e) {							/* the same groups: their parts of the picture are the same */
		u32 last = 0, any = 0;

		e = j + more[j] + 1;
		for (u32 i = j; i < e; i++)
			if (c->ps[i].depth && c->ps[i].n)
				last = i, any = 1;
		if (!any)
			continue;
		const u32 off = 2048 * box[j][1] + 2 * box[j][0];

		r = load(c, AT(c->tmp + 3, off), box[j], off);
		for (u32 i = j; i <= last && !r; i++) {
			const struct pass *q = c->ps + i;

			if (q->depth && q->n && !(r = deeper(c, (struct tg_shader *)q->fs)))
				r = one(c, q, &q->fs->deep, AT(c->tmp + 3, off), box[j], 2048 * box[j][1] + 2 * box[j][0], i < last ? TINYGPU_PASS_MORE : 0, reach(q, box[j]), q->n);
		}
	}
	*from = k; c->st.kept_depth++; return r;
}

static int passes(struct tg_ctx *c)
{
	int r = 0; struct tg_bo *t = c->tmp + 1; struct tg_shader *any = c->d ? c->d[0].s.fs : 0;

	if (!c->nps && !c->cleared)
		return 0;									/* (nothing but polygons without an area or outside: the picture stays) */
	if (!c->nps && !any)
		return -EINVAL;									/* (a clear alone: draw something outside the frame) */
	if (!c->nps) {
		struct num none[16] = { { 0 } };

		if (!new_pass(c, any, none, 0))
			return -ENOMEM;
		c->ps[0].plain = !!(c->ws->more & TG_MORE_GROUPS);
	}
	/* where all of it is: the records of most passes are where they have to be; then the others', the tables, and what has no room in the records */
	u32 at = c->at + (c->open < 0 ? 0 : 256), fa; char *m;
	for (u32 k = 0; k < c->nps; k++) {
		struct pass *q = c->ps + k; const int big = q->fs->numbers > 12;

		q->at = q->from; q->j = 0;
		if (!q->n || q->apart)
			q->at = at = ROUND(at, 256), at += (q->n + 1) * (128 << big);
	}
	at = ROUND(at, 256);
	for (u32 k = 0; k < c->nps; k++)
		c->ps[k].y = at, at += ROUND((c->ps[k].n + 1) * (c->ps[k].fs->numbers > 12 ? 8 : 4), 256);
	c->keep_at = at; c->keep_n = 0;
	if (c->ws->more & TG_MORE_GROUPS)								/* (each pass is drawn back once at most, and begins at most one group with depths; an empty picture) */
		for (u32 k = 0, any = 0; k < c->nps; k++)
			at += c->ps[k].depth ? any++ ? 1024 : 1536 : 512;
	fa = at; at += 4 * c->nfar;
	if ((r = need(c, at)))
		return r;
	m = t->map;
	if (c->nfar)
		memcpy(m + fa, c->far, 4 * c->nfar);
	int (*box)[4] = malloc(sizeof *box * c->nps); if (!box) return -ENOMEM;
	for (u32 k = 0; k < c->nps; k++)
		tiles(c, k, box[k]);
	/* Passes one after the other that do not look at the picture: a group, in which the depths stay. All of it has the same part of the picture. A pass that wants depths which are forgotten by then (more than a group
	 * can have, or one with another test or that looks at the picture came between) begins a group, with the depths from memory before it: save(), load() */
	unsigned char *more = calloc(c->nps, 2), *back = more + c->nps; int deep = 0; const int groups = !!(c->ws->more & TG_MORE_GROUPS); if (!more) { free(box); return -ENOMEM; }	/* more: how many of its group come behind it; back: the depths come first */
	for (u32 k = 0, e; k < c->nps; k = e) {
		int *b = box[k], x1 = b[0] + b[2], y1 = b[1] + b[3], lost = deep && c->ps[k].depth && c->ps[k].n, live = c->ps[k].depth;	/* live: the circuit has all depths so far */

		back[k] = lost && groups; c->st.lost_depth += lost && !groups; deep |= c->ps[k].depth && c->ps[k].n;
		for (e = k + 1; e < c->nps && e < k + 15 && c->ps[k].plain && c->ps[e].plain; e++) {
			const int *a = box[e]; const struct pass *q = c->ps + e;

			if (q->depth && q->n && deep && !live)
				break;
			live = q->depth && (live || !deep); deep |= q->depth && q->n;
			b[0] = a[0] < b[0] ? a[0] : b[0]; b[1] = a[1] < b[1] ? a[1] : b[1]; x1 = a[0] + a[2] > x1 ? a[0] + a[2] : x1; y1 = a[1] + a[3] > y1 ? a[1] + a[3] : y1;
		}
		b[2] = x1 - b[0]; b[3] = y1 - b[1];
		for (u32 j = k; j < e; j++) {
			if (j > k)
				memcpy(box[j], b, sizeof box[j]);
			more[j] = e - 1 - j;
		}
	}
	for (u32 i = 0; i < c->np; i++) {
		struct pair *p = c->p + i; struct pass *q = c->ps + p->pass; const int big = q->fs->numbers > 12, *b = box[p->pass], dx = 16 * b[0], dy = 16 * b[1]; const u32 j = q->j++; u32 *y = (u32 *)(m + q->y) + (j << big);

		y[0] = rows(p->x0 - dx, p->y0 - dy, p->x1 - dx, p->y1 - dy);
		if (big)
			y[1] = NOLINES;
		if (q->apart) {
			u32 to = q->at + j * (128 << big);

			memcpy(m + to, m + p->rec, 128 << big); p->rec = to;
		}
		if (dx | dy)
			for (u32 *w = (u32 *)(m + p->rec) + 13, g = 0; g < 4; g++)
				w[g] = (((w[g] & 0xffff) - dx) & 0xffff) | (w[g] - ((u32)dy << 16)) >> 16 << 16;
	}
	for (u32 i = 0; i < c->nad && !r; i++) {						/* addresses among the numbers */
		const struct adr *q = c->ad + i; const struct pair *p = c->p + q->pair; const int *b = box[p->pass]; struct num a = q->a;

		if (a.mode & FARS)
			a.v += fa, a.mode &= ~FARS;
		else
			a.v += a.bo == c->frame ? 2048 * b[1] + 2 * b[0] : 0;
		r = put_at(c, t, p->rec + 4 * q->word, a);
	}
	u32 saved = 0;
	for (u32 k = 0; k < c->nps && !r; k++) {
		struct pass *q = c->ps + k; const struct tg_shader *fs = q->fs; const int big = fs->numbers > 12, *b = box[k]; const u32 n = q->n + (q->restore || !q->n), off = 2048 * b[1] + 2 * b[0], end = ROUND(n * (1 << big), 64), ra = q->at + q->n * (128 << big); u32 *y = (u32 *)(m + q->y);

		for (u32 j = q->n << big; j < end; j++)
			y[j] = NOLINES;
		if (q->restore) {
			u32 *w = (u32 *)(m + ra);

			whole(c, fs, b, (u32 *)(m + q->at), w); y[q->n << big] = rows(0, 0, (int16_t)w[14], (int)w[15] >> 16);
			for (u32 i = q->adr; i < q->adr + q->nadr && !r; i++)
				for (int s = 0; s < 2 && !r && c->ad[i].word < 48 && (c->ad[i].word < 17 || c->ad[i].word > 31) && !(c->ad[i].a.mode & FARS); s++) {	/* (those of its first triangle) */
					int g = c->ad[i].word; struct num a = c->ad[i].a;

					a.v += a.bo == c->frame ? off : 0; r = put_at(c, t, ra + 4 * (!s ? g : g > 31 ? g + 16 : g == 11 ? 29 : 17 + g), a);
				}
		}
		const int first = !k || !more[k - 1], head = back[k]; u32 tl = 0, how = (q->plain && first && !head && (k || !c->cleared) ? TINYGPU_PASS_KEEP : 0) | (more[k] ? TINYGPU_PASS_MORE : 0);

		if (head) {
			if (!r)
				r = save(c, &saved, k, box, more);
			if (!r)
				r = load(c, AT(c->frame, c->off + off), b, off);
		}
		if (!first || more[k] || head)
			tl = reach(q, b);
		if (!first && !(q->depth && c->ps[k - 1].depth))
			how |= TINYGPU_PASS_DEPTH_ANEW;
		r = r ? r : one(c, q, &fs->code, AT(c->frame, c->off + off), b, off, how, (first && !head ? c->clear & 0xffff : 0) | tl, n);
		c->st.passes++; c->st.kept += q->restore; c->st.pairs += n; c->st.tiles += first ? b[2] / 64 * (b[3] / 32) : 0;
	}
	free(box); free(more); return r ? r : send(c);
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
