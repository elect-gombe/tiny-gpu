// SPDX-License-Identifier: MIT
#include "tg_dma.h"

void tg_dma_begin(struct tg_dma_list *l, struct tg_dma_rec *r, u32 at, int max) { l->r = r; l->at = at; l->max = max; l->n = 0; l->split = false; }

static void put(struct tg_dma_list *l, struct tg_dma_rec v)
{
	if (l->n)
		l->r[l->n - 1].next = l->at + 32 * l->n;
	v.next = 0; l->r[l->n++] = v;
}
/* the bytes from the first to behind the last; 0: they do not lie in the memory */
static u32 span(u32 at, u32 row, u32 rows, u32 pitch)
{
	u64 n = (u64)pitch * (rows - 1) + row;

	return at < DMA_TOP && n <= DMA_TOP - at ? (u32)n : 0;
}
static bool apart(u32 a, u32 na, u32 b, u32 nb) { return a + na <= b || b + nb <= a; }

int tg_dma_add(struct tg_dma_list *l, const struct tg_dma_rect *q)
{
	u32 k = q->kind & 15, small = k == DMA_HALF || k == DMA_SPLIT, in = k == DMA_MERGE ? q->row / 2 : q->row, out = small ? q->row / 2 : q->row, one = k == DMA_FILL || k == DMA_MERGE || (k == DMA_COPY && q->kind & DMA_SWAP) ? 3 : 1, d, s = 0, o;
	struct tg_dma_rec r;

	if ((k > DMA_MERGE && !small) || (q->kind & ~(15u | DMA_ASK | DMA_SWAP | DMA_UPPER)) || (k != DMA_HALF && q->kind & DMA_UPPER) || (k == DMA_FILL && (q->kind & DMA_SWAP)) || !q->row || !q->rows || q->row > 65535 || q->rows > 65535)
		return -1;
	if ((q->dst | out | q->dst_pitch) & one || q->dst_pitch > 65535 || (q->rows > 1 && q->dst_pitch < out))
		return -1;
	d = span(q->dst, out, q->rows, q->dst_pitch);
	if (!d)
		return -1;
	if (k != DMA_FILL) {
		one = small || (q->kind & DMA_SWAP && k == DMA_COPY) ? 3 : 1; s = span(q->src, in, q->rows, q->src_pitch);
		if (!s || (q->src | in | q->src_pitch) & one || q->src_pitch > 65535 || !apart(q->src, s, q->dst, d))
			return -1;
	}
	if (k == DMA_MERGE) {
		o = span(q->second, in, q->rows, q->second_pitch);
		if (!o || (q->second | q->second_pitch) & 1 || q->second_pitch > 65535 || !apart(q->second, o, q->dst, d))
			return -1;
	}
	if (k == DMA_SPLIT) {
		o = span(q->second, out, q->rows, q->dst_pitch);
		if (!o || q->second & 1 || q->second_pitch || !apart(q->second, o, q->dst, d) || !apart(q->second, o, q->src, s))
			return -1;
	}
	if (l->n + (k == DMA_SPLIT && !l->split) >= l->max)
		return -2;
	r = (struct tg_dma_rec) { .how = q->kind, .src = k == DMA_FILL ? 0 : q->src, .dst = q->dst, .second = k == DMA_COPY || k == DMA_HALF ? 0 : q->second,
		.size = q->rows << 16 | q->row, .pitch = q->dst_pitch << 16 | (k == DMA_FILL ? 0 : q->src_pitch), .pitch2 = k == DMA_MERGE ? q->second_pitch : 0 };
	if (k == DMA_SPLIT && !l->split) {	/* the lower halves, then the upper ones; who asks is told after both */
		r.how = DMA_HALF | (q->kind & DMA_SWAP); r.second = 0; put(l, r);
		r.how |= DMA_UPPER | (q->kind & DMA_ASK); r.dst = q->second;
	}
	put(l, r);
	return 0;
}

int tg_dma_add_line(struct tg_dma_list *l, u32 dst, u32 src, u32 bytes)
{
	const u32 row = 32768; u32 whole = bytes / row, rest = bytes % row; int was = l->n, e = 0; struct tg_dma_rect q = { .kind = DMA_COPY, .src = src, .dst = dst, .src_pitch = row, .dst_pitch = row };

	if (!bytes || bytes > DMA_TOP || src >= DMA_TOP || dst >= DMA_TOP || bytes > DMA_TOP - src || bytes > DMA_TOP - dst || !apart(src, bytes, dst, bytes))
		return -1;
	if (whole) {
		q.row = row; q.rows = whole; e = tg_dma_add(l, &q);
	}
	if (!e && rest) {
		q.src += whole * row; q.dst += whole * row; q.row = rest; q.rows = 1; e = tg_dma_add(l, &q);
	}
	if (e)
		l->n = was;
	if (e && was)
		l->r[was - 1].next = 0;
	return e;
}

int tg_dma_add_card(struct tg_dma_list *l, u32 mem, u32 bytes, bool to_card)
{
	int was = l->n;

	if (!bytes || bytes % 512 || mem % 32 || mem >= DMA_TOP || bytes > DMA_TOP - mem)
		return -1;
	while (bytes) {
		u32 n = bytes < DMA_ROW ? bytes : DMA_ROW;

		if (l->n == l->max) {
			l->n = was;
			if (was)
				l->r[was - 1].next = 0;
			return -2;
		}
		put(l, (struct tg_dma_rec) { .how = to_card ? DMA_TO_SD : DMA_FROM_SD, .src = to_card ? mem : 0, .dst = to_card ? 0 : mem, .size = 1u << 16 | n, .pitch = n << 16 | n });
		mem += n; bytes -= n;
	}
	return 0;
}
