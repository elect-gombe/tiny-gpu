// SPDX-License-Identifier: MIT
/* see tg_job.h */
#include "tg_job.h"

struct tg_ck {
	const u32 *c; u32 words;
	const struct drm_tinygpu_reloc *r; u32 nr, ir;	/* ir: the first relocation of the commands not yet used */
	const struct tg_bo_range *bo;
	u32 bad;
};

/* the relocation at word w, or NULL. Words are asked for in rising order; one that nobody asked for is an error */
static const struct drm_tinygpu_reloc *tg_at(struct tg_ck *k, u32 w)
{
	const struct drm_tinygpu_reloc *r = k->r + k->ir;

	if (k->ir >= k->nr || r->where != TINYGPU_RELOC_CMDS || r->at != w)
		return 0;
	k->ir++;
	return r;
}

/* word w has to be an address with `bytes` bytes behind it. The buffer itself begins at a multiple of 4 KB (all
 * GEM buffers do), so the offset's alignment is the address's */
static int tg_addr(struct tg_ck *k, u32 w, u64 bytes, u32 align)
{
	const struct drm_tinygpu_reloc *r = tg_at(k, w);

	k->bad = w;
	if (!r || r->mode != TINYGPU_RELOC_WORD || r->delta % align)
		return -EINVAL;
	if ((u64)r->delta + bytes > k->bo[r->bo].size)
		return -EINVAL;
	return 0;
}

static void tg_consts(struct tg_ck *k, u32 w)
{
	u32 j;

	for (j = 0; j < 16; j++)
		tg_at(k, w + j);			/* (any number may stand in a constant) */
}

static int tg_launch(struct tg_ck *k, u32 w)
{
	const u32 *c = k->c + w;

	k->bad = w;
	if (c[0] >> 16 != TINYGPU_L_WORDS)
		return -EINVAL;
	if (tg_addr(k, w + TINYGPU_L_PROG, 4096, 4096))
		return -EINVAL;
	k->bad = w + TINYGPU_L_THREADS;
	if (!c[TINYGPU_L_THREADS] || c[TINYGPU_L_THREADS] > TG_MAX_LAUNCH)
		return -EINVAL;
	tg_consts(k, w + TINYGPU_L_CONST);
	return 0;
}

static int tg_pass(struct tg_ck *k, u32 w)
{
	const u32 *c = k->c + w; u32 f = c[TINYGPU_P_FLAGS], big = f & TINYGPU_PASS_RECORDS_64, n = c[TINYGPU_P_PAIRS], pw = c[TINYGPU_P_SIZE] & 0xffff, ph = c[TINYGPU_P_SIZE] >> 16, a, b;

	k->bad = w;
	if (c[0] >> 16 != TINYGPU_P_WORDS)
		return -EINVAL;
	k->bad = w + TINYGPU_P_FLAGS;
	if (f & ~(TINYGPU_PASS_RECORDS_64 | TINYGPU_PASS_PIXEL_Y))
		return -EINVAL;
	k->bad = w + TINYGPU_P_PAIRS;
	if (!n || n > (big ? 8191 : 16383))
		return -EINVAL;
	k->bad = w + TINYGPU_P_CLEAR;
	if (c[TINYGPU_P_CLEAR] >> 16)
		return -EINVAL;
	k->bad = w + TINYGPU_P_SIZE;
	if (!c[TINYGPU_P_SIZE])
		pw = TG_WIDTH, ph = TG_HEIGHT;
	if (!pw || !ph || pw > TG_MAX_PICTURE || ph > TG_MAX_PICTURE || pw & 63 || ph & 31)
		return -EINVAL;
	if (tg_addr(k, w + TINYGPU_P_PROG, 4096, 4096) ||
	    tg_addr(k, w + TINYGPU_P_FB, (u64)TG_STRIDE * ph, TG_FB_ALIGN) ||
	    tg_addr(k, w + TINYGPU_P_RECORDS, (u64)n * (big ? 256 : 128), 256) ||
	    tg_addr(k, w + TINYGPU_P_YTABLE, ((u64)n * (big ? 8 : 4) + 31) & ~31ull, 128))
		return -EINVAL;
	a = c[TINYGPU_P_TEXSIZE] & 15; b = c[TINYGPU_P_TEXSIZE] >> 4;
	k->bad = w + TINYGPU_P_TEXSIZE;
	if (a < 3 || a > 8 || b < 3 || b > 8)
		return -EINVAL;
	if (k->ir < k->nr && k->r[k->ir].where == TINYGPU_RELOC_CMDS && k->r[k->ir].at == w + TINYGPU_P_TEX) {
		if (tg_addr(k, w + TINYGPU_P_TEX, 2ull << (a + b), 4096))
			return -EINVAL;
	} else if (c[TINYGPU_P_TEX]) {
		k->bad = w + TINYGPU_P_TEX;
		return -EINVAL;
	}
	tg_consts(k, w + TINYGPU_P_CONST);
	return 0;
}

#define TG_PASS_OPS 32

int tg_check(const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *rel, u32 nrel,
	     const struct tg_bo_range *bo, u32 nbo, struct tg_count *count, u32 *err)
{
	struct tg_ck k = { cmds, words, rel, nrel, 0, bo, 0 }; u32 j, w, own = 1; int prev = 0, e = 0;

	count->launches = count->ops = 0;
	*err = 0;
	if (!words || words > TG_MAX_CMD_WORDS || nrel > TG_MAX_RELOCS || nbo > TG_MAX_BOS)
		return -EINVAL;
	for (j = 0; j < nrel; j++) {			/* each by itself */
		const struct drm_tinygpu_reloc *r = rel + j;

		*err = j;
		if (r->bo >= nbo || r->mode > TINYGPU_RELOC_HALF || (r->delta & 3) || r->delta >= bo[r->bo].size)
			return -EINVAL;
		if (r->where == TINYGPU_RELOC_CMDS) {
			if (!own || r->at >= words || (j && r->at <= rel[j - 1].at))
				return -EINVAL;
		} else {
			own = 0;
			if (r->where >= nbo || r->at >= bo[r->where].size / 4)
				return -EINVAL;
		}
	}
	for (w = 0; w < words && !e; w += cmds[w] >> 16) {
		u32 type = cmds[w] & 0xffff, n = cmds[w] >> 16;

		k.bad = w;
		if (!n || n > words - w) {
			e = -EINVAL;
		} else if (type == TINYGPU_CMD_LAUNCH) {
			e = tg_launch(&k, w); count->launches++;
			if (prev != TINYGPU_CMD_LAUNCH)
				count->ops += 3;
		} else if (type == TINYGPU_CMD_PASS) {
			e = tg_pass(&k, w); count->ops += TG_PASS_OPS;
		} else {
			e = -EINVAL;
		}
		if (e)
			break;
		prev = type;
	}
	if (!e && k.ir < nrel && rel[k.ir].where == TINYGPU_RELOC_CMDS) {	/* one that points at a word that is no address */
		k.bad = rel[k.ir].at; e = -EINVAL;
	}
	*err = e ? k.bad : 0;
	return e;
}

u32 tg_reloc_value(const struct drm_tinygpu_reloc *r, const struct tg_bo_range *bo, u32 base)
{
	u32 a = bo[r->bo].addr + r->delta;

	return r->mode == TINYGPU_RELOC_WORD ? a >> 2 : r->mode == TINYGPU_RELOC_BYTE ? base + a : (base + a) >> 1;
}

u32 tg_build(const u32 *cmds, u32 words, u32 *desc, u32 desc_at, u32 region, struct tg_op *ops)
{
	struct tg_op *o = ops; u32 w, j, n = 0, *last = 0, pw, ph;
#define OP(k, r, v) (*o++ = (struct tg_op){ (k), (r), (v) })

	for (w = 0; w < words; w += cmds[w] >> 16) {
		const u32 *c = cmds + w;

		if ((c[0] & 0xffff) == TINYGPU_CMD_LAUNCH) {
			u32 *d = desc + TG_DESC_WORDS * n;

			if (!last) {
				OP(TG_REG, 0, 0);
				OP(TG_LIST, 0, (desc_at >> 2) + TG_DESC_WORDS * n);
				OP(TG_WAIT_DONE, 0, 0);
			} else {
				*last &= ~1u;
			}
			d[0] = 3; d[1] = c[TINYGPU_L_THREADS];
			d[2] = d[3] = d[4] = d[5] = region >> 2;
			d[6] = c[TINYGPU_L_PROG]; d[7] = 0;
			for (j = 0; j < 16; j++)
				d[8 + j] = c[TINYGPU_L_CONST + j];
			last = d; n++;
			continue;
		}
		last = 0;
		pw = c[TINYGPU_P_SIZE] ? c[TINYGPU_P_SIZE] & 0xffff : TG_WIDTH; ph = c[TINYGPU_P_SIZE] ? c[TINYGPU_P_SIZE] >> 16 : TG_HEIGHT;
		OP(TG_PROGRAM, 0, c[TINYGPU_P_PROG]);
		OP(TG_REG, 0, (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_RECORDS_64 ? 0x31 : 1) | (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_PIXEL_Y ? 6 : 4));
		OP(TG_REG, 0x1a, c[TINYGPU_P_TEX]);
		OP(TG_REG, 0x1b, c[TINYGPU_P_TEXSIZE]);
		OP(TG_REG, 0x18, 0);
		for (j = 0; j < 16; j++)			/* (counted from the write to register 0 on) */
			OP(TG_REG, 0x0c, c[TINYGPU_P_CONST + j]);
		/* the size: the 138K's circuit draws 640 x 480 whatever is written, until its register is connected */
		OP(TG_REG, 2, 1u << 17 | 1u << 16 | ((ph - 1) & 63) << 8 | (ph - 1) / 64 << 4 | (pw - 1) / 64);
		OP(TG_REG, 0x1c, c[TINYGPU_P_FB]);
		OP(TG_REG, 0x1d, c[TINYGPU_P_RECORDS]);
		OP(TG_REG, 0x1f, c[TINYGPU_P_YTABLE]);
		OP(TG_REG, 0x17, c[TINYGPU_P_CLEAR]);
		OP(TG_WAIT_IDLE, 0, 0);
		OP(TG_REG, 1, 4);
		OP(TG_WAIT_IDLE, 0, 0);
		OP(TG_REG, 1, (c[TINYGPU_P_PAIRS] << (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_RECORDS_64 ? 1 : 0)) << 16 | 0x10);
		OP(TG_REG, 1, 8);
		OP(TG_WAIT_IDLE, 0, 0);
	}
#undef OP
	return o - ops;
}

int tg_step(struct tg_run *r, const struct tg_io *io)
{
	for (; r->at < r->n; r->at++) {
		const struct tg_op *o = r->op + r->at;

		switch (o->kind) {
		case TG_REG:
			io->wr(io->p, TG_IO_REG(o->reg), o->val);
			break;
		case TG_PROGRAM:
			io->wr(io->p, TG_IO_CTRL(0), 1);
			io->wr(io->p, TG_IO_CTRL(6), o->val);
			io->wr(io->p, TG_IO_CTRL(0), 0);
			break;
		case TG_LIST:
			io->wr(io->p, TG_IO_CTRL(7), o->val);
			break;
		case TG_WAIT_IDLE:
			if (io->rd(io->p) & (TG_ST_BUSY | TG_ST_MEM | TG_ST_REG_PEND))
				return 0;
			break;
		case TG_WAIT_DONE:
			if (!(io->rd(io->p) & TG_ST_DONE))
				return 0;
			break;
		}
	}
	return 1;
}
