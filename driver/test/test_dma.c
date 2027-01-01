// SPDX-License-Identifier: MIT
/* gcc -fsanitize=undefined,address test_dma.c ../common/tg_dma.c: random jobs through the records and the model of the DMA, against plain loops; what must be refused; nothing beside the target changes. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../common/tg_dma.h"
#define SIZE (4u << 20)
#define BASE 0x01000000u
static u8 mem[SIZE] __attribute__((aligned(32))), want[SIZE], card[SIZE], sent[SIZE];
static u8 *at(u32 a) { static u8 none; if (a - BASE < SIZE) return mem + (a - BASE); printf("outside: %x\n", a); exit(1); return &none; }
#define FM(a) at(a)
#define FD_PRINT printf
#include "fake_dma.h"
static u32 seed = 1; static u32 rnd(u32 n) { seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return seed % n; }
static u32 rd(u32 a, int n) { u32 v = 0; while (n--) v = v << 8 | want[a - BASE + n]; return v; }
static void wr(u32 a, int n, u32 v) { for (; n--; a++, v >>= 8) want[a - BASE] = v; }
static u32 swap(u32 v) { return (v & 0xff00ff00) | (v >> 16 & 255) | (v & 255) << 16; }
static void go(struct tg_dma_list *l) { u32 h = l->at; int n = 0; while (h) { if (h != l->at + 32 * n++) printf("chain broken\n"), exit(1); h = fd_step(h); } if (n != l->n) printf("%d records of %d\n", n, l->n), exit(1); }
int main(int argc, char **argv)
{
	int rounds = argc > 1 ? atoi(argv[1]) : 3000, bad = 0, no = 0, made[7] = { 0 }, one = 0; struct tg_dma_list l;

	for (u32 i = 0; i < SIZE; i++) mem[i] = rnd(256);
	for (int r = 0; r < rounds; r++) {		/* the list in the first 4 KB, pictures behind it */
		memcpy(want, mem, SIZE); tg_dma_begin(&l, (void *)mem, BASE, 128); l.split = rnd(2); fd_no_split = !l.split; u8 before[4096]; int jobs = 1 + rnd(6);
		for (int j = 0; j < jobs; j++) {
			struct tg_dma_rect q = { .kind = (u32[]){ DMA_COPY, DMA_FILL, DMA_MERGE, DMA_HALF, DMA_SPLIT }[rnd(5)] }; u32 u = 2; if (q.kind == DMA_HALF && rnd(2)) q.kind |= DMA_UPPER; if (q.kind != DMA_FILL && rnd(2)) q.kind |= DMA_SWAP; if (q.kind != DMA_COPY) u = 4; u32 k = q.kind & 15, small = k == DMA_HALF || k == DMA_SPLIT, du = small ? 2 : u;
			q.row = u * (1 + rnd(400)); q.rows = 1 + rnd(200); u32 half = k == DMA_MERGE ? q.row / 2 : q.row; q.src_pitch = half + (k == DMA_MERGE ? 2 : u) * rnd(50) ; q.second_pitch = half + 2 * rnd(50); q.dst_pitch = (small ? q.row / 2 : q.row) + du * rnd(50);
			q.src = BASE + 4096 + (k == DMA_MERGE ? 2 : u) * rnd(SIZE / 4 / (k == DMA_MERGE ? 2 : u)); q.second = k == DMA_FILL ? seed : BASE + 4096 + 2 * rnd(SIZE / 8); q.dst = BASE + SIZE / 2 + du * rnd(SIZE / 4 / du); if (k == DMA_SPLIT) { q.second_pitch = 0; q.second = q.dst + q.rows * q.dst_pitch + 2 * rnd(500); if (rnd(2)) { u32 x = q.dst; q.dst = q.second; q.second = x; } }
			if (tg_dma_add(&l, &q)) { printf("refused: kind %x\n", q.kind); bad++; continue; }
			made[k]++; one += k == DMA_SPLIT && l.split;
			for (u32 y = 0; y < q.rows; y++) for (u32 x = 0; x < half; x += k == DMA_MERGE ? 2 : k || q.kind & DMA_SWAP ? 4 : 2) {
				u32 s = q.src + y * q.src_pitch + x, d = q.dst + y * q.dst_pitch;
				if (k == DMA_FILL) wr(d + x, 4, q.second); else if (k == DMA_MERGE) { u32 v = rd(s, 2) | rd(q.second + y * q.second_pitch + x, 2) << 16; wr(d + 2 * x, 4, q.kind & DMA_SWAP ? swap(v) : v); }
				else if (k == DMA_SPLIT) { u32 v = rd(s, 4); if (q.kind & DMA_SWAP) v = swap(v); wr(d + x / 2, 2, v); wr(q.second + y * q.dst_pitch + x / 2, 2, v >> 16); }
				else if (k == DMA_HALF) { u32 v = rd(s, 4); if (q.kind & DMA_SWAP) v = swap(v); wr(d + x / 2, 2, q.kind & DMA_UPPER ? v >> 16 : v); }
				else if (q.kind & DMA_SWAP) wr(d + x, 4, swap(rd(s, 4))); else wr(d + x, 2, rd(s, 2));
			}
		}
		if (!rnd(3)) { u32 n = 2 * (1 + rnd(SIZE / 8)), s = BASE + 4096 + 2 * rnd(SIZE / 8), d = BASE + SIZE / 2 + 2 * rnd(SIZE / 8); if (tg_dma_add_line(&l, d, s, n)) bad++, printf("line refused\n"); else memcpy(want + (d - BASE), want + (s - BASE), n); }
		if (!rnd(3)) { u32 n = 512 * (1 + rnd(1000)), a = BASE + 4096 + 32 * rnd(SIZE / 128); bool to = rnd(2); if (tg_dma_add_card(&l, a, n, to)) bad++, printf("card refused\n"); else {
			made[to ? 4 : 3]++; fd_card = card; fd_card_at = 0; for (u32 i = 0; i < n; i++) card[i] = to ? 0 : rnd(256); if (to) memcpy(sent, want + (a - BASE), n); else memcpy(want + (a - BASE), card, n);
			memcpy(before, mem, 4096); go(&l); if (fd_card_at != n || (to && memcmp(sent, card, n))) bad++, printf("card: wrong\n"); goto look; } }
		memcpy(before, mem, 4096); go(&l);
look:		if (memcmp(mem, before, 4096) || memcmp(mem + 4096, want + 4096, SIZE - 4096)) { bad++; printf("round %d: unlike\n", r); if (bad > 5) break; }
	}
	{	/* what the circuit cannot do */
		static struct tg_dma_rec few[2] __attribute__((aligned(32))); const struct tg_dma_rect ok = { DMA_COPY, BASE, 0, BASE + 65536, 64, 4, 128, 0, 128 };
		struct { const char *n; struct tg_dma_rect q; } t[32]; int n = 0;
#define T(name, ...) do { t[n].n = name; t[n].q = ok; __VA_ARGS__; n++; } while (0)
		T("odd source", t[n].q.src++); T("odd target", t[n].q.dst++); T("odd row", t[n].q.row++); T("no rows", t[n].q.rows = 0); T("no bytes", t[n].q.row = 0); T("overlap", t[n].q.dst = BASE + 256); T("above the memory", t[n].q.dst = DMA_TOP - 64);
		T("the source above it", t[n].q.src = 0xfffffff0u); T("65,536 bytes", t[n].q.row = 65536); T("rows on each other", t[n].q.dst_pitch = 32); T("a pitch too long", t[n].q.src_pitch = 65536); T("kind 7", t[n].q.kind = 7); T("split, its second pitch", t[n].q.kind = DMA_SPLIT; t[n].q.second = BASE + 4096; t[n].q.second_pitch = 2); T("split on its source", t[n].q.kind = DMA_SPLIT; t[n].q.second = BASE + 440); T("split on itself", t[n].q.kind = DMA_SPLIT; t[n].q.second = BASE + 65536 + 414); T("split, odd", t[n].q.kind = DMA_SPLIT; t[n].q.second = BASE + 4097); T("split and upper", t[n].q.kind = DMA_SPLIT | DMA_UPPER; t[n].q.second = BASE + 4096); T("upper without half", t[n].q.kind = DMA_UPPER); T("half, its source", t[n].q.kind = DMA_HALF; t[n].q.src += 2); T("half, its row", t[n].q.kind = DMA_HALF; t[n].q.row = 62); T("half, its pitch", t[n].q.kind = DMA_HALF; t[n].q.src_pitch = 126); T("half, its target", t[n].q.kind = DMA_HALF; t[n].q.dst++); T("half, its rows on each other", t[n].q.kind = DMA_HALF; t[n].q.dst_pitch = 30); T("half a pixel of a merge", t[n].q.kind = DMA_MERGE; t[n].q.second = 0; t[n].q.row = 62);
		T("swap off the pixels", t[n].q.kind |= DMA_SWAP; t[n].q.src += 2);
		for (int i = 0; i < n; i++) { tg_dma_begin(&l, few, BASE, 2); if (tg_dma_add(&l, &t[i].q) != -1 || l.n) bad++, printf("taken: %s\n", t[i].n); else no++; }
		{ struct tg_dma_rect sp = ok; sp.kind = DMA_SPLIT | DMA_ASK; sp.second = BASE + 4096; tg_dma_begin(&l, few, BASE, 2); if (tg_dma_add(&l, &sp) || l.n != 2 || few[0].how != DMA_HALF || few[1].how != (DMA_HALF | DMA_UPPER | DMA_ASK) || few[0].next != BASE + 32 || few[1].next) bad++, printf("split in two\n"); else no++;
		  tg_dma_begin(&l, few, BASE, 2); if (tg_dma_add(&l, &ok) || tg_dma_add(&l, &sp) != -2 || l.n != 1 || few[0].next) bad++, printf("full list, split\n"); else no++; l.split = true; if (tg_dma_add(&l, &sp) || l.n != 2 || few[1].how != (DMA_SPLIT | DMA_ASK)) bad++, printf("split\n"); else no++; }
		tg_dma_begin(&l, few, BASE, 2); if (tg_dma_add(&l, &ok) || tg_dma_add_line(&l, BASE, BASE + SIZE, 40000) != -2 || l.n != 1 || few[0].next) bad++, printf("full list\n"); else no++;
		if (tg_dma_add_card(&l, BASE, 200 * 1024, true) != -2 || l.n != 1 || few[0].next) bad++, printf("full list, card\n"); else no++;
		if (tg_dma_add_card(&l, BASE + 16, 512, true) != -1 || tg_dma_add_card(&l, BASE, 100, true) != -1 || tg_dma_add_line(&l, BASE, BASE + 10, 20) != -1 || tg_dma_add_line(&l, BASE, BASE + 10, 0) != -1) bad++, printf("card or line taken\n"); else no += 4;
	}
	printf("dma: %d copies, %d fills, %d merges, %d halves, %d splits (%d in one record), %d from and %d to the card; %d refused as they should be; %d wrong\n", made[0], made[1], made[2], made[5], made[6], one, made[3], made[4], no, bad + (int)fd_bad); return bad || fd_bad;
}
