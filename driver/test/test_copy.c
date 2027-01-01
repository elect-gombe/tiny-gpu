/* SPDX-License-Identifier: MIT */
/* Jobs of launches, passes, tables and copies in any order, on the GPU's and the DMA's model (ws_sim.c) against the same steps by the CPU: test_copy DIR JOBS SEED. Every byte of all buffers is compared.
 * TGM_COPY=7 (a split is two records) has to end with the same sum as without it. With TGM_COPY=0, 1 or 3 also: what this DMA cannot do is refused. */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../common/tg_dma.h"
#include "../user/tg_draw.h"
#include "ws_sim.h"

/* dst[i] = src[i] + c[17] for each thread i; c[16], c[18]: dst, src in half words */
static const u32 program[] = { 0x60f41380, 32, 0x6087e000, 0, 0x60842000, 0, 0x61001980, 18, 0x61082000, 0, 0x61881880, 0, 0x62001980, 17, 0x618c8000, 0, 0x61001980, 16, 0x61082000, 0, 0x60086900, 0, 0xf0000000, 0 };
enum { NB = 3, C = TINYGPU_RELOC_CMDS, CODE = NB, REC, ALL, STEPS = 12 };	/* the buffers with numbers in them, the program, the passes' records */
static const u32 bytes[NB] = { 1 << 20, 300000, 2048 * 512 };			/* (the last one also takes pictures) */
static u32 seed; static u32 rnd(u32 n) { seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return seed % n; }
static struct tg_bo b[ALL]; static u8 *want[NB];
static u32 cmds[STEPS * TINYGPU_T_WORDS], nc, nr; static struct drm_tinygpu_reloc rel[STEPS * 8];
static u32 *cmd(u32 type, u32 words) { u32 *c = cmds + nc; memset(c, 0, 4 * words); c[0] = type | words << 16; nc += words; return c; }
static void at(u32 *w, u32 bo, u32 delta, u32 mode) { rel[nr++] = (struct drm_tinygpu_reloc){ w - cmds, C, bo, delta, mode }; }
static u32 rd(const u8 *p, int n) { u32 v = 0; memcpy(&v, p, n); return v; }
static u32 swap(u32 v) { return (v & 0xff00ff00) | (v >> 16 & 255) | (v & 255) << 16; }

static void launch(void)
{
	u32 n = 16 * (1 + rnd(62)), d = rnd(NB), s = rnd(NB), da = 4 * rnd(b[d].size / 4 - n), sa = 4 * rnd(b[s].size / 4 - n), v = seed, *c, t[992];

	if (d == s && da < sa + 4 * n && sa < da + 4 * n)
		da = sa;						/* (or a thread would see what another one has just written) */
	c = cmd(TINYGPU_CMD_LAUNCH, TINYGPU_L_WORDS); c[TINYGPU_L_THREADS] = n; c[TINYGPU_L_CONST + 1] = v;
	at(c + TINYGPU_L_PROG, CODE, 0, TINYGPU_RELOC_WORD); at(c + TINYGPU_L_CONST, d, da, TINYGPU_RELOC_HALF); at(c + TINYGPU_L_CONST + 2, s, sa, TINYGPU_RELOC_HALF);
	for (u32 i = 0; i < n; i++) t[i] = rd(want[s] + sa + 4 * i, 4) + v;
	memcpy(want[d] + da, t, 4 * n);
}
static void pass(void)		/* no triangle in it: the colour all over the picture */
{
	u32 w = 64 * (1 + rnd(16)), h = 32 * (1 + rnd(10)), k = NB - 1, to = 128 * rnd((1024 - w) / 64 + 1) + 2048 * rnd(512 - h + 1), col = rnd(65536), *c = cmd(TINYGPU_CMD_PASS, TINYGPU_P_WORDS);

	c[TINYGPU_P_PAIRS] = 1; c[TINYGPU_P_CLEAR] = col; c[TINYGPU_P_TEXSIZE] = 0x33; c[TINYGPU_P_SIZE] = w | h << 16;
	at(c + TINYGPU_P_PROG, CODE, 0, 0); at(c + TINYGPU_P_FB, k, to, 0); at(c + TINYGPU_P_RECORDS, REC, 256, 0); at(c + TINYGPU_P_YTABLE, REC, 0, 0);
	for (u32 y = 0; y < h; y++) for (u32 x = 0; x < w; x++) memcpy(want[k] + to + 2048 * y + 2 * x, &col, 2);
}
static int splits;
static int copy(int can)	/* 0: this one is not allowed, nothing was added */
{
	struct tg_dma_rec two[2]; struct tg_dma_list l; struct tg_dma_rect q = { .kind = (u32[]){ DMA_COPY, DMA_FILL, DMA_MERGE, DMA_HALF, DMA_SPLIT }[rnd(can & 4 ? 5 : can & 2 ? 3 : 2)] }; u32 k = q.kind, wide = rnd(3) ? 1 + rnd(200) : 1 + rnd(16000), u, small = k == DMA_HALF || k == DMA_SPLIT, half, out, du, d = rnd(NB), s = rnd(NB), o = rnd(NB), room, *c;

	if (can & 2 && k != DMA_FILL && rnd(2)) q.kind |= DMA_SWAP;
	if (k == DMA_HALF && rnd(2)) q.kind |= DMA_UPPER;
	u = q.kind == DMA_COPY ? 2 : 4; q.row = u * wide; if (q.row > 65535) q.row = 65532; half = k == DMA_MERGE ? q.row / 2 : q.row; out = small ? q.row / 2 : q.row; du = small ? 2 : u;
	q.rows = 1 + rnd(rnd(3) ? 20 : 300); q.dst_pitch = out + du * rnd(50); u32 v = k == DMA_MERGE ? 2 : u; q.src_pitch = rnd(8) ? half + v * rnd(50) : 0; q.second_pitch = half + 2 * rnd(50);
	if (q.dst_pitch > 65535 || q.src_pitch > 65535 || q.second_pitch > 65535) return 0;
#define PLACE(m, bo, pitch, row, step) do { if ((pitch) * (q.rows - 1) + (row) > b[bo].size) return 0; room = b[bo].size - (pitch) * (q.rows - 1) - (row); m = ((bo) + 1) << 24 | (step) * rnd(room / (step) + 1); } while (0)
	PLACE(q.dst, d, q.dst_pitch, out, du); if (k != DMA_FILL) PLACE(q.src, s, q.src_pitch, half, v); if (k == DMA_MERGE) PLACE(q.second, o, q.second_pitch, half, 2); if (k == DMA_SPLIT) { PLACE(q.second, o, q.dst_pitch, out, 2); q.second_pitch = 0; } if (k == DMA_FILL) q.second = seed;
	tg_dma_begin(&l, two, 0, 2); if (tg_dma_add(&l, &q)) return 0;		/* (read and written places overlap) */
	c = cmd(TINYGPU_CMD_COPY, TINYGPU_C_WORDS); c[TINYGPU_C_FLAGS] = q.kind; c[TINYGPU_C_ROW] = q.row; c[TINYGPU_C_ROWS] = q.rows; c[TINYGPU_C_DST_PITCH] = q.dst_pitch;
	at(c + TINYGPU_C_DST, d, q.dst & 0xffffff, TINYGPU_RELOC_PLACE);
	if (k == DMA_FILL) c[TINYGPU_C_SECOND] = q.second; else at(c + TINYGPU_C_SRC, s, q.src & 0xffffff, TINYGPU_RELOC_PLACE), c[TINYGPU_C_SRC_PITCH] = q.src_pitch;
	if (k == DMA_MERGE || k == DMA_SPLIT) at(c + TINYGPU_C_SECOND, o, q.second & 0xffffff, TINYGPU_RELOC_PLACE), c[TINYGPU_C_SECOND_PITCH] = q.second_pitch;
	for (u32 y = 0; y < q.rows; y++) for (u32 x = 0; x < half; x += k == DMA_FILL ? 4 : v) {
		u8 *t = want[d] + (q.dst & 0xffffff) + y * q.dst_pitch + (k == DMA_MERGE ? 2 * x : small ? x / 2 : x), *f = want[s] + (q.src & 0xffffff) + y * q.src_pitch + x; u32 n = 4, w = q.second;
		if (k == DMA_MERGE) w = rd(f, 2) | rd(want[o] + (q.second & 0xffffff) + y * q.second_pitch + x, 2) << 16; else if (k != DMA_FILL) n = v, w = rd(f, n);
		if (q.kind & DMA_SWAP) w = swap(w);
		if (k == DMA_SPLIT) { u32 up = w >> 16; n = 2; memcpy(want[o] + (q.second & 0xffffff) + y * q.dst_pitch + x / 2, &up, 2); }
		if (k == DMA_HALF) n = 2, w = q.kind & DMA_UPPER ? w >> 16 : w;
		memcpy(t, &w, n);
	}
	splits += k == DMA_SPLIT; return 1;
}

int main(int n, char **a)
{
	int jobs = n > 2 ? atoi(a[2]) : 300, bad = 0; u32 made[4] = { 0 }, h[ALL]; seed = n > 3 ? 2 * atoi(a[3]) + 1 : 1; struct tg_winsys *ws = tg_winsys_sim(a[1], "model"); const char *e = getenv("TGM_COPY"); int can = e ? atoi(e) : 15; u32 sum = 0;

	if ((ws->more >> 2 & 7) != ((u32)can & 7)) printf("WRONG: more is %x\n", ws->more), bad++;
	for (int k = 0; k < ALL; k++) { if (ws->create(ws, k < NB ? bytes[k] : 4096, 0, b + k)) return 1; h[k] = b[k].handle; if (k < NB) { want[k] = malloc(b[k].size); for (u32 i = 0; i < b[k].size / 4; i++) ((u32 *)b[k].map)[i] = rnd(~0u); memcpy(want[k], b[k].map, b[k].size); } }
	memcpy(b[CODE].map, program, sizeof program); for (int i = 0; i < 32; i++) ((u32 *)b[REC].map)[i] = 0x80007fff;
	if (can < 7) {		/* what has to be refused: all (0), or SWAP, MERGE and HALF (1), or HALF (3) */
		for (int k = 0; k < 4; k++) { u32 *c; if (k == 3 ? can & 4 : k && can & 2) continue; nc = nr = 0; c = cmd(TINYGPU_CMD_COPY, TINYGPU_C_WORDS); c[TINYGPU_C_FLAGS] = (u32[]){ TINYGPU_COPY_COPY, TINYGPU_COPY_SWAP, TINYGPU_COPY_MERGE, TINYGPU_COPY_HALF }[k]; c[TINYGPU_C_ROW] = 8; c[TINYGPU_C_ROWS] = 1; at(c + TINYGPU_C_DST, 0, 0, 3); at(c + TINYGPU_C_SRC, 1, 0, 3); if (k == 2) at(c + TINYGPU_C_SECOND, 1, 0, 3);
			c[TINYGPU_C_DST_PITCH] = c[TINYGPU_C_SRC_PITCH] = 8; int r = ws->submit(ws, cmds, nc, rel, nr, h, ALL); if (r != (can & 1 && !k ? 0 : -EINVAL)) printf("WRONG: copy %d: %d\n", k, r), bad++; if (!r) memcpy(want[0], want[1], 8); }
		if (!(can & 1)) { printf("no DMA: copies are refused, %d wrong\n", bad); return bad; }
	}
	for (int j = 0; j < jobs && bad < 5; j++) {
		int steps = 1 + rnd(STEPS), run = 0; nc = nr = 0;
		for (int k = 0; k < steps; k++) {
			u32 q = rnd(8);
			if (q < 5 && run) q = 4;			/* (some chains are long) */
			if (q < 2) launch(), made[0]++; else if (q < 4) pass(), made[1]++; else if (q < 7) { while (!copy(can)) ; made[2]++; } else { cmd(TINYGPU_CMD_TABLE, TINYGPU_T_WORDS); made[3]++; }
			run = q >= 4 && q < 7 && rnd(3);
		}
		if (getenv("TG_LIST")) for (u32 w = 0; w < nc; w += cmds[w] >> 16) if ((cmds[w] & 0xffff) == TINYGPU_CMD_TABLE) goto next;	/* (such a circuit has no tables) */
		int r = ws->submit(ws, cmds, nc, rel, nr, h, ALL);
		if (r) { printf("job %d: %d\n", j, r); return 1; }
		for (int k = 0; k < NB; k++) if (memcmp(want[k], b[k].map, b[k].size)) { u32 i = 0; while (want[k][i] == ((u8 *)b[k].map)[i]) i++; printf("job %d of %d steps: buffer %d unlike from byte %x on\n", j, steps, k, i); bad++; memcpy(want[k], b[k].map, b[k].size); }
		continue;
next:		for (int k = 0; k < NB; k++) memcpy(want[k], b[k].map, b[k].size);
	}
	for (int k = 0; k < NB; k++) for (u32 i = 0; i < b[k].size / 4; i++) sum = (sum << 5 | sum >> 27) ^ ((u32 *)b[k].map)[i];
	if (can & 4 && jobs >= 50 && !splits) bad++, printf("no split among them\n");
	printf("%d jobs: %u launches, %u passes, %u copies (%d splits), %u tables, sum %08x; %d wrong%s\n", jobs, made[0], made[1], made[2], splits, made[3], sum, bad, tg_sim_stray() ? ", STRAY" : ""); return bad || tg_sim_stray();
}
