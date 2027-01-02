// SPDX-License-Identifier: MIT
/* see tg_job.h */
#include "tg_job.h"

struct tg_ck {
	const u32 *c; u32 words;
	const struct drm_tinygpu_reloc *r; u32 nr, ir;	/* ir: the first relocation of the commands not yet used */
	const struct tg_bo_range *bo;
	u32 bad, caps; int table;	/* table: there was one */
	u32 group, size; const struct drm_tinygpu_reloc *fb;	/* passes of a group so far that ends behind this command; its picture */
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
static int tg_addr_as(struct tg_ck *k, u32 w, u64 bytes, u32 align, u32 mode)
{
	const struct drm_tinygpu_reloc *r = tg_at(k, w);

	k->bad = w;
	if (!r || r->mode != mode || r->delta % align)
		return -EINVAL;
	if ((u64)r->delta + bytes > k->bo[r->bo].size)
		return -EINVAL;
	return 0;
}

static int tg_addr(struct tg_ck *k, u32 w, u64 bytes, u32 align) { return tg_addr_as(k, w, bytes, align, TINYGPU_RELOC_WORD); }

static int tg_consts(struct tg_ck *k, u32 w)
{
	u32 j;

	for (j = 0; j < 16; j++) {
		const struct drm_tinygpu_reloc *r = tg_at(k, w + j);			/* (any number may stand in a constant) */

		if (r && r->mode == TINYGPU_RELOC_PLACE) {	/* (that one is for copies) */
			k->bad = w + j;
			return -EINVAL;
		}
	}
	return 0;
}

static int tg_launch(struct tg_ck *k, u32 w)
{
	const u32 *c = k->c + w; u32 dma = (c[0] & 0xffff) == TINYGPU_CMD_LAUNCH_DMA, n, pairs;

	k->bad = w;
	if (c[0] >> 16 != (dma ? TINYGPU_D_WORDS : TINYGPU_L_WORDS) || (dma && !(k->caps & TG_CAP_ONCHIP)))
		return -EINVAL;
	n = c[TINYGPU_L_THREADS]; pairs = dma ? c[TINYGPU_D_FLAGS] & TINYGPU_DMA_PAIRS : 0;	/* (the program and the threads: the same words in both) */
	if (tg_addr(k, w + TINYGPU_L_PROG, 4096, 4096))
		return -EINVAL;
	k->bad = w + TINYGPU_L_THREADS;
	if (!n || n > (dma ? TG_MAX_DMA : TG_MAX_LAUNCH) || (n % TG_LAUNCH_STEP && (dma || !(k->caps & TG_CAP_ANY))))
		return -EINVAL;
	if (!dma)
		return tg_consts(k, w + TINYGPU_L_CONST);
	k->bad = w + TINYGPU_D_FLAGS;
	if (c[TINYGPU_D_FLAGS] & ~TINYGPU_DMA_PAIRS)
		return -EINVAL;
	if (tg_addr(k, w + TINYGPU_D_INPUT, 32ull * n, 128) ||		/* (n is a multiple of 16: no burst reads more) */
	    (pairs && tg_addr(k, w + TINYGPU_D_OUTPUT, 128ull * n, 128)))
		return -EINVAL;
	k->bad = w + TINYGPU_D_OUTPUT;
	if (!pairs && c[TINYGPU_D_OUTPUT])
		return -EINVAL;
	return tg_consts(k, w + TINYGPU_D_CONST);
}

static int tg_pass(struct tg_ck *k, u32 w)
{
	const u32 *c = k->c + w; u32 f = c[TINYGPU_P_FLAGS], big = f & TINYGPU_PASS_RECORDS_64, n = c[TINYGPU_P_PAIRS], pw = c[TINYGPU_P_SIZE] & 0xffff, ph = c[TINYGPU_P_SIZE] >> 16, a, b; const struct drm_tinygpu_reloc *r;

	k->bad = w;
	if (c[0] >> 16 != TINYGPU_P_WORDS)
		return -EINVAL;
	k->bad = w + TINYGPU_P_FLAGS;
	if (f & ~(TINYGPU_PASS_RECORDS_64 | TINYGPU_PASS_PIXEL_Y | TINYGPU_PASS_SHORT_RECORDS | TINYGPU_PASS_NEIGHBOURS |
		  (k->caps & TG_CAP_ONE_LIST ? TINYGPU_PASS_KEEP | TINYGPU_PASS_MORE | TINYGPU_PASS_DEPTH_ANEW : 0)))
		return -EINVAL;
	if (f & (k->group ? TINYGPU_PASS_KEEP : TINYGPU_PASS_DEPTH_ANEW) || (f & TINYGPU_PASS_MORE && k->group == TG_MAX_GROUP - 1))
		return -EINVAL;
	if (f & TINYGPU_PASS_SHORT_RECORDS && (big || !k->table))	/* (no table: it would be drawn with another job's) */
		return -EINVAL;
	k->bad = w + TINYGPU_P_PAIRS;
	if (!n || n > (big ? 8191 : 16383))
		return -EINVAL;
	k->bad = w + TINYGPU_P_CLEAR;
	if (k->group || f & TINYGPU_PASS_MORE) {
		u32 t = c[TINYGPU_P_CLEAR] >> 16;

		if ((t & 15) > (t >> 4 & 15) || (t >> 8 & 15) > t >> 12)
			return -EINVAL;
	} else if (c[TINYGPU_P_CLEAR] >> 16) {
		return -EINVAL;
	}
	k->bad = w + TINYGPU_P_SIZE;
	if (!c[TINYGPU_P_SIZE])
		pw = TG_WIDTH, ph = TG_HEIGHT;
	if (!pw || !ph || pw > TG_MAX_PICTURE || ph > TG_MAX_PICTURE || pw & 63 || ph & 31)
		return -EINVAL;
	if (k->caps & TG_CAP_FIXED)
		pw = TG_WIDTH, ph = TG_HEIGHT;
	if (k->group && c[TINYGPU_P_SIZE] != k->size)
		return -EINVAL;
	if (tg_addr(k, w + TINYGPU_P_PROG, 4096, 4096) ||
	    tg_addr(k, w + TINYGPU_P_FB, (u64)TG_STRIDE * (ph - 1) + 2 * pw, TG_FB_ALIGN))
		return -EINVAL;
	r = k->r + k->ir - 1;				/* (the picture's) */
	if (k->group && (r->bo != k->fb->bo || r->delta != k->fb->delta))
		return -EINVAL;
	k->fb = r; k->size = c[TINYGPU_P_SIZE]; k->group = f & TINYGPU_PASS_MORE ? k->group + 1 : 0;
	if (tg_addr(k, w + TINYGPU_P_RECORDS, (u64)n * (big ? 256 : 128), 256) ||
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
	return tg_consts(k, w + TINYGPU_P_CONST);
}

/* the bytes from the first to behind the last one */
static u64 tg_span(u32 row, u32 rows, u32 pitch) { return (u64)pitch * (rows - 1) + row; }

/* The rules are those of tg_dma_add() (tg_dma.c); test_job.c compares the two */
static int tg_copy(struct tg_ck *k, u32 w)
{
	const u32 *c = k->c + w; u32 f = c[TINYGPU_C_FLAGS], swap = f & TINYGPU_COPY_SWAP, kind = f & ~(TINYGPU_COPY_SWAP | TINYGPU_COPY_UPPER), row = c[TINYGPU_C_ROW], rows = c[TINYGPU_C_ROWS], split = kind == TINYGPU_COPY_SPLIT, half = split || kind == TINYGPU_COPY_HALF, out, in, one, j; u64 n[3];
	const struct drm_tinygpu_reloc *r = k->r + k->ir;	/* (DST, SRC, SECOND: one after the other) */

	k->bad = w;
	if (c[0] >> 16 != TINYGPU_C_WORDS || !(k->caps & TG_CAP_COPY))
		return -EINVAL;
	k->bad = w + TINYGPU_C_FLAGS;
	if (half ? !(k->caps & TG_CAP_HALF) || (split && f & TINYGPU_COPY_UPPER) : kind > TINYGPU_COPY_MERGE || f & TINYGPU_COPY_UPPER || (kind == TINYGPU_COPY_FILL && swap) || ((kind == TINYGPU_COPY_MERGE || swap) && !(k->caps & TG_CAP_MERGE)))
		return -EINVAL;
	one = half || (kind == TINYGPU_COPY_COPY && !swap) ? 2 : 4;	/* what is written: so many bytes at once */
	k->bad = w + TINYGPU_C_ROW;
	if (!row || row > 65535 || row % (half ? 4 : one))
		return -EINVAL;
	out = half ? row / 2 : row;
	k->bad = w + TINYGPU_C_ROWS;
	if (!rows || rows > 65535)
		return -EINVAL;
	for (j = TINYGPU_C_DST_PITCH; j <= TINYGPU_C_SECOND_PITCH; j++) {
		k->bad = w + j;
		if (c[j] > 65535)
			return -EINVAL;
	}
	k->bad = w + TINYGPU_C_DST_PITCH;
	if (c[TINYGPU_C_DST_PITCH] % one || (rows > 1 && c[TINYGPU_C_DST_PITCH] < out))		/* (rows on each other: which one stays is not said) */
		return -EINVAL;
	n[0] = tg_span(out, rows, c[TINYGPU_C_DST_PITCH]);
	if (tg_addr_as(k, w + TINYGPU_C_DST, n[0], one, TINYGPU_RELOC_PLACE))
		return -EINVAL;
	k->bad = w + TINYGPU_C_SRC;
	if (kind == TINYGPU_COPY_FILL)				/* (its SECOND is any number) */
		return c[TINYGPU_C_SRC] ? -EINVAL : 0;
	in = 1;
	if (kind == TINYGPU_COPY_MERGE)
		in = one = 2, row /= 2;
	if (half)
		one = 4;
	for (j = 1; j <= in; j++) {				/* SRC, SECOND; their pitches in the same order */
		k->bad = w + TINYGPU_C_DST_PITCH + j;
		if (c[TINYGPU_C_DST_PITCH + j] % one)
			return -EINVAL;
		n[j] = tg_span(row, rows, c[TINYGPU_C_DST_PITCH + j]);
		if (tg_addr_as(k, w + TINYGPU_C_DST + j, n[j], one, TINYGPU_RELOC_PLACE))
			return -EINVAL;
		if (r[j].bo == r[0].bo && r[j].delta < r[0].delta + n[0] && r[0].delta < r[j].delta + n[j])	/* (two buffers never share a byte) */
			return -EINVAL;
	}
	if (split) {						/* the other target */
		k->bad = w + TINYGPU_C_SECOND_PITCH;
		if (c[TINYGPU_C_SECOND_PITCH] || tg_addr_as(k, w + TINYGPU_C_SECOND, n[0], 2, TINYGPU_RELOC_PLACE))
			return -EINVAL;
		for (j = 0; j < 2; j++)
			if (r[j].bo == r[2].bo && r[j].delta < r[2].delta + n[0] && r[2].delta < r[j].delta + n[j])
				return -EINVAL;
		return 0;
	}
	k->bad = w + TINYGPU_C_SECOND;
	return in == 1 && c[TINYGPU_C_SECOND] ? -EINVAL : 0;
}

/* a SPLIT that the circuit does not have */
static u32 tg_in_two(const u32 *c, u32 caps) { return (c[TINYGPU_C_FLAGS] & 15) == TINYGPU_COPY_SPLIT && !(caps & TG_CAP_SPLIT); }

#define TG_PASS_OPS 32
#define TG_LIST_OPS 3
#define TG_CHAIN_OPS 3
#define TG_TABLE_OPS 66

int tg_check(const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *rel, u32 nrel,
	     const struct tg_bo_range *bo, u32 nbo, struct tg_count *count, u32 *err, u32 caps)
{
	struct tg_ck k = { cmds, words, rel, nrel, 0, bo, 0, caps, 0, 0, 0, 0 }; u32 j, w, own = 1; int list = 0, chain = 0, e = 0;	/* list, chain: one is being made */

	count->launches = count->ops = count->words = count->copies = 0;
	*err = 0;
	if (!words || words > TG_MAX_CMD_WORDS || nrel > TG_MAX_RELOCS || nbo > TG_MAX_BOS)
		return -EINVAL;
	for (j = 0; j < nrel; j++) {			/* each by itself */
		const struct drm_tinygpu_reloc *r = rel + j; u32 place = r->mode == TINYGPU_RELOC_PLACE && r->where == TINYGPU_RELOC_CMDS;	/* (which commands may have that: tg_consts, tg_addr) */

		*err = j;
		if (r->bo >= nbo || (r->mode > TINYGPU_RELOC_HALF && !place) || (r->delta & (place ? 1 : 3)) || r->delta >= bo[r->bo].size)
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
		if (type != TINYGPU_CMD_COPY)
			chain = 0;
		if (!n || n > words - w || (k.group && type != TINYGPU_CMD_PASS)) {
			e = -EINVAL;
		} else if (type == TINYGPU_CMD_LAUNCH || type == TINYGPU_CMD_LAUNCH_DMA) {
			e = tg_launch(&k, w); count->launches++; count->words += TG_DESC_WORDS;
			count->ops += list ? 0 : TG_LIST_OPS; list = 1;
		} else if (type == TINYGPU_CMD_PASS && caps & TG_CAP_ONE_LIST) {
			e = tg_pass(&k, w); count->words += TG_PASS_WORDS;
			count->ops += list ? 0 : TG_LIST_OPS; list = 1;
		} else if (type == TINYGPU_CMD_PASS) {
			e = tg_pass(&k, w); count->ops += TG_PASS_OPS; list = 0;
		} else if (type == TINYGPU_CMD_TABLE && caps & TG_CAP_ONCHIP && n == TINYGPU_T_WORDS) {
			k.table = 1; count->ops += TG_TABLE_OPS; list = 0;
		} else if (type == TINYGPU_CMD_COPY) {
			e = tg_copy(&k, w); count->copies++;
			count->words += !e && tg_in_two(cmds + w, caps) ? 2 * TG_COPY_WORDS : TG_COPY_WORDS;
			count->ops += chain ? 0 : TG_CHAIN_OPS; chain = 1; list = 0;
		} else {
			e = -EINVAL;
		}
		if (e)
			break;
	}
	if (!e && k.group) {					/* the rest of a group is missing */
		k.bad = words - TINYGPU_P_WORDS; e = -EINVAL;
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

	return r->mode == TINYGPU_RELOC_PLACE ? a : r->mode == TINYGPU_RELOC_WORD ? a >> 2 : r->mode == TINYGPU_RELOC_BYTE ? base + a : (base + a) >> 1;
}

u32 tg_build(const u32 *cmds, u32 words, u32 *desc, u32 desc_at, u32 region, struct tg_op *ops, u32 caps)
{
	struct tg_op *o = ops; u32 w, j, *d = desc, *last = 0, *chain = 0, pw, ph, mode, size, pairs, group = 0, *first = 0, prog[TG_MAX_GROUP];	/* group: passes so far of the one that first begins */
#define OP(k, r, v) (*o++ = (struct tg_op){ (k), (r), (v) })

	for (w = 0; w < words; w += cmds[w] >> 16) {
		const u32 *c = cmds + w; u32 type = c[0] & 0xffff;

		if (type == TINYGPU_CMD_COPY) {				/* a record for the DMA: struct tg_dma_rec; the flags are the same numbers */
			u32 kind = c[TINYGPU_C_FLAGS] & 15, fill = kind == TINYGPU_COPY_FILL, merge = kind == TINYGPU_COPY_MERGE, two = tg_in_two(c, caps);

			last = 0;
			for (j = 0; j <= two; j++) {
				u32 at = desc_at + 4 * (u32)(d - desc);

				if (!chain) {
					OP(TG_WAIT_IDLE, 0, 0);			/* (what the passes and launches before it have written is in the memory) */
					OP(TG_COPY, 0, at);
					OP(TG_WAIT_COPY, 0, 0);
				} else {
					*chain = at;
				}
				chain = d; o[-1].val++;
				d[0] = 0; d[1] = two ? (c[TINYGPU_C_FLAGS] & TINYGPU_COPY_SWAP) | TINYGPU_COPY_HALF | (j ? TINYGPU_COPY_UPPER : 0) : c[TINYGPU_C_FLAGS];
				d[2] = fill ? 0 : c[TINYGPU_C_SRC]; d[3] = c[j ? TINYGPU_C_SECOND : TINYGPU_C_DST]; d[4] = two ? 0 : c[TINYGPU_C_SECOND];	/* (0 where it has no meaning: tg_copy) */
				d[5] = c[TINYGPU_C_ROWS] << 16 | c[TINYGPU_C_ROW]; d[6] = c[TINYGPU_C_DST_PITCH] << 16 | (fill ? 0 : c[TINYGPU_C_SRC_PITCH]); d[7] = merge ? c[TINYGPU_C_SECOND_PITCH] : 0;
				d += TG_COPY_WORDS;
			}
			continue;
		}
		chain = 0;
		if (type == TINYGPU_CMD_TABLE) {
			last = 0;
			OP(TG_REG, 0, 5);
			for (j = 0; j < 64; j++)			/* (the first 16 are the places of a pass's constants) */
				OP(TG_REG, 0x0c, j < 16 ? 0 : c[1 + j - 16]);
			OP(TG_REG, 0, 0);
			continue;
		}
		if (!group && (type != TINYGPU_CMD_PASS || caps & TG_CAP_ONE_LIST)) {	/* goes into a list: the one that is there or a new one. (A group is one of the list's: its first word says whether it is the last) */
			if (!last) {
				OP(TG_REG, 0, 0);
				OP(TG_LIST, 0, (desc_at >> 2) + (u32)(d - desc));
				OP(TG_WAIT_DONE, 0, 0);
			} else {
				*last &= ~1u;
			}
			last = d;
		}
		if (type != TINYGPU_CMD_PASS) {
			u32 dma = type == TINYGPU_CMD_LAUNCH_DMA; const u32 *k = c + (dma ? TINYGPU_D_CONST : TINYGPU_L_CONST);

			d[0] = 3; d[1] = c[TINYGPU_L_THREADS];
			d[2] = d[3] = d[4] = d[5] = region >> 2;
			if (dma) {
				/* the count of slots, the input 8 words before its first one; 1 << 31: a pair's input has 8 words, not 16 */
				d[1] |= c[TINYGPU_D_FLAGS] & TINYGPU_DMA_PAIRS ? c[TINYGPU_L_THREADS] << 17 | 1u << 31 : c[TINYGPU_L_THREADS] << 16;
				d[3] = c[TINYGPU_D_INPUT] - 8; d[4] = c[TINYGPU_D_OUTPUT];
			}
			d[6] = c[TINYGPU_L_PROG]; d[7] = 0;
			for (j = 0; j < 16; j++)
				d[8 + j] = k[j];
			d += TG_DESC_WORDS;
			continue;
		}
		pw = c[TINYGPU_P_SIZE] ? c[TINYGPU_P_SIZE] & 0xffff : TG_WIDTH; ph = c[TINYGPU_P_SIZE] ? c[TINYGPU_P_SIZE] >> 16 : TG_HEIGHT;
		mode = (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_RECORDS_64 ? 0x31 : 1) | (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_PIXEL_Y ? 6 : 4) | (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_NEIGHBOURS ? 0x40 : 0);	/* (0x40: only circuits with QMG look at it) */
		size = 1u << 17 | 1u << 16 | ((ph - 1) & 63) << 8 | (ph - 1) / 64 << 4 | (pw - 1) / 64;
		pairs = (c[TINYGPU_P_PAIRS] << (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_RECORDS_64 ? 1 : 0)) << 16;
		if (caps & TG_CAP_ONE_LIST) {
			d[0] = 5; d[1] = pairs;
			d[2] = d[3] = d[4] = d[5] = 0;
			d[6] = c[TINYGPU_P_PROG]; d[7] = 0;
			if (group || c[TINYGPU_P_FLAGS] & TINYGPU_PASS_MORE) {
				prog[group] = d[6];
				for (j = 0; prog[j] != d[6]; j++)	/* (programs have numbers; the same one has the same number) */
					;
				d[7] = c[TINYGPU_P_CLEAR] >> 16 | (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_DEPTH_ANEW ? 1u << 16 : 0) | j << 20;
				if (!group)
					first = d;
				if (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_MORE)
					group++;
				else
					*first |= group << 8, group = 0;
			}
			d[8] = mode; d[9] = c[TINYGPU_P_TEX]; d[10] = c[TINYGPU_P_TEXSIZE]; d[11] = c[TINYGPU_P_CLEAR] & 0xffff;
			d[12] = size | (c[TINYGPU_P_FLAGS] & TINYGPU_PASS_KEEP ? 1u << 18 : 0); d[13] = c[TINYGPU_P_FB]; d[14] = c[TINYGPU_P_RECORDS]; d[15] = c[TINYGPU_P_YTABLE];
			for (j = 0; j < 16; j++)
				d[16 + j] = c[TINYGPU_P_CONST + j];
			d += TG_PASS_WORDS;
			continue;
		}
		last = 0;
		OP(TG_PROGRAM, 0, c[TINYGPU_P_PROG]);
		OP(TG_REG, 0, mode);
		OP(TG_REG, 0x1a, c[TINYGPU_P_TEX]);
		OP(TG_REG, 0x1b, c[TINYGPU_P_TEXSIZE]);
		OP(TG_REG, 0x18, 0);
		for (j = 0; j < 16; j++)			/* (counted from the write to register 0 on) */
			OP(TG_REG, 0x0c, c[TINYGPU_P_CONST + j]);
		/* the size: the 138K's circuit draws 640 x 480 whatever is written, until its register is connected */
		OP(TG_REG, 2, size);
		OP(TG_REG, 0x1c, c[TINYGPU_P_FB]);
		OP(TG_REG, 0x1d, c[TINYGPU_P_RECORDS]);
		OP(TG_REG, 0x1f, c[TINYGPU_P_YTABLE]);
		OP(TG_REG, 0x17, c[TINYGPU_P_CLEAR]);
		OP(TG_WAIT_IDLE, 0, 0);
		OP(TG_REG, 1, 4);
		OP(TG_WAIT_IDLE, 0, 0);
		OP(TG_REG, 1, pairs | 0x10);
		OP(TG_REG, 1, 8);
		OP(TG_WAIT_IDLE, 0, 0);
	}
#undef OP
	return o - ops;
}

int tg_step(struct tg_run *r, const struct tg_io *io)
{
	int e;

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
		case TG_COPY:
			e = io->copy ? io->copy(io->p, o->val) : -ENODEV;
			if (e)
				return e;
			break;
		case TG_WAIT_COPY:
			e = io->copied(io->p, o->val);
			if (e <= 0)
				return e;
			break;
		}
	}
	return 1;
}
