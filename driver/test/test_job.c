/* tg_job.c: jobs that are right pass and give the registers of run_demo138.py's frame; each way to be wrong is refused;
 * random jobs never make the driver read past its arrays (built with -fsanitize) and what passes stays in its buffers. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../common/tg_dma.h"
#include "../common/tg_job.h"
typedef struct drm_tinygpu_reloc R;
#define OK(x) do { if (!(x)) { printf("FAILED %s:%d %s\n", __FILE__, __LINE__, #x); exit(1); } } while (0)
enum { C = TINYGPU_RELOC_CMDS };
static u32 cmds[19 * 2 + 27]; static R rel[16]; static struct tg_bo_range bo[4];
static int good(void)
{
	static const u32 at[] = { 1, 20, 19 * 2 + 2, 19 * 2 + 3, 19 * 2 + 4, 19 * 2 + 5, 19 * 2 + 8, 19 * 2 + 12 };
	static const u32 b[] = { 0, 0, 0, 1, 2, 2, 3, 3 }, dl[] = { 4096, 8192, 0, 0, 0, 256 * 36, 0, 512 }, md[] = { 0, 0, 0, 0, 0, 0, 0, 2 };
	memset(cmds, 0, sizeof cmds); u32 *p = cmds + 38;
	for (int k = 0; k < 2; k++) { u32 *l = cmds + 19 * k; l[0] = 1 | 19 << 16; l[2] = 32 * (k + 1); for (int j = 0; j < 16; j++) l[3 + j] = 100 * k + j; }
	p[0] = 2 | 27 << 16; p[6] = 36; p[7] = 0x865; p[9] = 0x67;
	for (int j = 0; j < 8; j++) rel[j] = (R){ at[j], C, b[j], dl[j], md[j] };
	bo[0] = (struct tg_bo_range){ 0x400000, 12288 }; bo[1] = (struct tg_bo_range){ 0, 983040 }; bo[2] = (struct tg_bo_range){ 0x540000, 256 * 36 + 160 }; bo[3] = (struct tg_bo_range){ 0x240000, 32768 };
	return 8;
}
static struct tg_count n; static u32 err;
static u32 fixed; static int chk(int nr) { return tg_check(cmds, 65, rel, nr, bo, 4, &n, &err, fixed); }
struct fake { u32 log[256][2], k, busy; };
static void wr(void *p, u32 w, u32 v) { struct fake *f = p; OK(!f->busy); f->log[f->k][0] = w; f->log[f->k++][1] = v; if (w == 39 || (w == 1 && (v & 12))) f->busy = 3; }
static u32 rd(void *p) { struct fake *f = p; if (f->busy) { f->busy--; return 2; } return 32; }
/* the DMA: busy for two looks, then `end` */
static u32 started, looks; static int end_as, start_as;
static int copy(void *p, u32 at) { (void)p; started = at; looks = 0; return start_as; }
static int copied(void *p, u32 n) { (void)p; OK(started && n); return looks++ < 2 ? 0 : end_as; }

/* CMD_COPY */
static void copies(void)
{
	static u32 c[19 * 2 + 27 + 5 * 10]; static R q[40]; struct tg_bo_range b[4] = { { 0x100000, 1 << 20 }, { 0x200000, 65536 }, { 0x300000, 983040 }, { 0x400000, 65536 } }; int nq, bad = 0, same[2] = { 0 }; const u32 caps = TG_CAPS(1 << 20) | TG_CAP_COPY | TG_CAP_MERGE | TG_CAP_HALF | TG_CAP_SPLIT; u32 W, e; struct tg_count n;
	const u32 L0 = 0, C1 = 19, C2 = 29, L2 = 39, P = 58, C3 = 85, C4 = 95, C5 = 105;
	/* a launch, two copies, a launch and a pass, three copies */
#define ONE(w, f, rw, rs, dp, sp, s2) do { c[w] = 5 | 10 << 16; c[(w) + 1] = f; c[(w) + 5] = rw; c[(w) + 6] = rs; c[(w) + 7] = dp; c[(w) + 8] = sp; c[(w) + 9] = s2; } while (0)
#define NEW() do { memset(c, 0, sizeof c); nq = 0; W = sizeof c / 4; c[L0] = c[L2] = 1 | 19 << 16; c[L0 + 2] = c[L2 + 2] = 32; q[nq++] = (R){ L0 + 1, C, 1, 0, 0 }; ONE(C1, 0, 200, 10, 256, 300, 0); q[nq++] = (R){ C1 + 2, C, 0, 4098, 3 }; q[nq++] = (R){ C1 + 3, C, 2, 2, 3 }; \
	ONE(C2, 1, 64, 3, 64, 0, 0); c[C2 + 4] = 0xdeadbeef; q[nq++] = (R){ C2 + 2, C, 0, 0, 3 }; q[nq++] = (R){ L2 + 1, C, 1, 4096, 0 }; c[P] = 2 | 27 << 16; c[P + 6] = 1; c[P + 9] = 0x33; q[nq++] = (R){ P + 2, C, 1, 0, 0 }; q[nq++] = (R){ P + 3, C, 2, 0, 0 }; q[nq++] = (R){ P + 4, C, 3, 0, 0 }; q[nq++] = (R){ P + 5, C, 3, 256, 0 }; \
	ONE(C3, 0x202, 400, 7, 512, 202, 204); q[nq++] = (R){ C3 + 2, C, 0, 8, 3 }; q[nq++] = (R){ C3 + 3, C, 0, 65538, 3 }; q[nq++] = (R){ C3 + 4, C, 3, 6, 3 }; ONE(C4, 0x200, 40, 1, 0, 0, 0); q[nq++] = (R){ C4 + 2, C, 3, 4, 3 }; q[nq++] = (R){ C4 + 3, C, 3, 64, 3 }; ONE(C5, 0, 2, 65535, 2, 0, 0); q[nq++] = (R){ C5 + 2, C, 0, 0, 3 }; q[nq++] = (R){ C5 + 3, C, 0, 131070, 3 }; } while (0)
#define CHK(k) tg_check(c, W, q, nq, b, 4, &n, &e, k)
	NEW(); OK(!CHK(caps) && n.launches == 2 && n.copies == 5 && n.words == 2 * 24 + 32 + 5 * 8 && n.ops == 3 + 3 + 3 + 3);
	OK(CHK(caps & ~TG_CAP_COPY) == -EINVAL && e == C1); OK(CHK(caps & ~TG_CAP_MERGE) == -EINVAL && e == C3 + 1); OK(CHK(TG_CAP_MERGE) == -EINVAL && e == C1); OK(!CHK(TG_CAP_COPY | TG_CAP_MERGE) && n.ops == 3 + 3 + 3 + 32 + 3 && n.words == 48 + 40);
	OK(!CHK(caps)); for (int j = 0; j < nq; j++) c[q[j].at] = tg_reloc_value(q + j, b, TG_SHADER_BASE(TG_MEMORY)); OK(c[C1 + 2] == 0x101002 && c[C1 + 3] == 0x300002);
	struct tg_op o[12]; u32 d[120]; const u32 at = 0x7f0000; OK(tg_build(c, W, d, at, 0x7d0000, o, caps) == 12);
	static const u8 kinds[] = { TG_REG, TG_LIST, TG_WAIT_DONE, TG_WAIT_IDLE, TG_COPY, TG_WAIT_COPY, TG_REG, TG_LIST, TG_WAIT_DONE, TG_WAIT_IDLE, TG_COPY, TG_WAIT_COPY }; for (int j = 0; j < 12; j++) OK(o[j].kind == kinds[j]);
	OK(o[1].val == at / 4 && o[4].val == at + 96 && o[5].val == 2 && o[7].val == at / 4 + 24 + 16 && o[10].val == at + 4 * (24 + 16 + 24 + 32) && o[11].val == 3 && d[0] == 3 && d[40] == 2 && d[64] == 5);
	{	/* the records: those that tg_dma_add() makes */
		struct tg_dma_rec r[3]; struct tg_dma_list l; OK(sizeof(struct tg_dma_rec) == 4 * TG_COPY_WORDS); OK((int)DMA_COPY == TINYGPU_COPY_COPY && (int)DMA_FILL == TINYGPU_COPY_FILL && (int)DMA_MERGE == TINYGPU_COPY_MERGE && DMA_SWAP == TINYGPU_COPY_SWAP && (int)DMA_HALF == TINYGPU_COPY_HALF && DMA_UPPER == TINYGPU_COPY_UPPER && (int)DMA_SPLIT == TINYGPU_COPY_SPLIT);
		tg_dma_begin(&l, r, at + 96, 3); OK(!tg_dma_add(&l, &(struct tg_dma_rect){ 0, 0x300002, 0, 0x101002, 200, 10, 300, 0, 256 }) && !tg_dma_add(&l, &(struct tg_dma_rect){ 1, 0, 0xdeadbeef, 0x100000, 64, 3, 0, 0, 64 })); OK(!memcmp(r, d + 24, 64));
		tg_dma_begin(&l, r, at + 384, 3); OK(!tg_dma_add(&l, &(struct tg_dma_rect){ 0x202, 0x110002, 0x400006, 0x100008, 400, 7, 202, 204, 512 }) && !tg_dma_add(&l, &(struct tg_dma_rect){ 0x200, 0x400040, 0, 0x400004, 40, 1, 0, 0, 0 }) && !tg_dma_add(&l, &(struct tg_dma_rect){ 0, 0x11fffe, 0, 0x100000, 2, 65535, 0, 0, 2 })); OK(!memcmp(r, d + 96, 96));
	}
	{	/* the steps: nothing goes on before a chain has ended; what an error does */
		struct fake f = { .k = 0 }; struct tg_io io = { wr, rd, &f, copy, copied }; struct tg_run r = { o, 12, 0 }; int t = 0, g; end_as = 1; start_as = 0; started = 0;
		while (!(g = tg_step(&r, &io))) { OK(t++ < 100); if (r.at == 5) OK(started == at + 96 && f.k == 2); if (r.at == 11) OK(started == at + 384); } OK(g == 1 && looks == 3 && t >= 4);
		end_as = -EIO; f.k = 0; r.at = 0; t = 0; while (!(g = tg_step(&r, &io))) OK(t++ < 100); OK(g == -EIO && r.at == 5); end_as = 1; start_as = -EBUSY; f.k = 0; r.at = 0; while (!(g = tg_step(&r, &io))) OK(t++ < 100); OK(g == -EBUSY && r.at == 4);
		io.copy = 0; r.at = 4; OK(tg_step(&r, &io) == -ENODEV);
	}
#define BADC(...) do { NEW(); __VA_ARGS__; if (CHK(caps) != -EINVAL) { printf("allowed: %s\n", #__VA_ARGS__); exit(1); } bad++; } while (0)
	BADC(c[C1] = 5 | 9 << 16); BADC(c[C1 + 1] = 3); BADC(c[C1 + 1] = 0x100); BADC(c[C2 + 1] = 0x201); BADC(c[C1 + 1] = 0x200); BADC(c[C1 + 5] = 0); BADC(c[C1 + 5] = 201); BADC(c[C1 + 5] = 65536); BADC(c[C1 + 6] = 0); BADC(c[C1 + 6] = 65536); BADC(c[C1 + 7] = 198); BADC(c[C1 + 7] = 65536); BADC(c[C1 + 7] = 257); BADC(c[C1 + 8] = 301); BADC(c[C1 + 8] = 65536); BADC(c[C1 + 4] = 1);
	BADC(c[C2 + 3] = 4); BADC(c[C2 + 5] = 62); BADC(c[C2 + 7] = 66); BADC(q[3].delta = 2); BADC(q[3].delta = (1 << 20) - 188); BADC(q[1].mode = 0); BADC(q[1].mode = 4); BADC(q[0].mode = 3); BADC(q[1].delta = 4099); BADC(q[1].delta = (1 << 20) - 2502); BADC(q[2].delta = 983040 - 2898); BADC(memmove(q + 1, q + 2, (nq - 2) * sizeof *q); nq--);
	BADC(c[C3 + 5] = 402); BADC(q[9].delta = 6); BADC(q[10].delta = 65537); BADC(q[11].delta = 7); BADC(c[C3 + 9] = 203); BADC(q[11] = (R){ C3 + 4, C, 0, 3000, 3 }); BADC(q[10].delta = 3478); BADC(q[13].delta = 40); BADC(q[13].delta = 66); BADC(q[15].delta = 131068); BADC(q[nq++] = (R){ 5, 1, 0, 0, 3 }); BADC(memmove(q + 2, q + 1, (nq - 1) * sizeof *q); nq++; q[1] = (R){ 5, C, 0, 0, 3 }); 
	NEW(); q[1].delta = (1 << 20) - 2504; OK(!CHK(caps)); NEW(); q[2].delta = 983040 - 2900; OK(!CHK(caps)); NEW(); q[3].delta = (1 << 20) - 192; OK(!CHK(caps)); NEW(); q[10].delta = 3480; OK(!CHK(caps)); NEW(); q[13].delta = 44; OK(!CHK(caps));		/* up to the last byte */
	NEW(); c[C4 + 1] = 0x605; OK(!CHK(caps)); q[12].delta = 2; OK(!CHK(caps)); OK(CHK(caps & ~TG_CAP_HALF) == -EINVAL && e == C4 + 1); BADC(c[C4 + 1] = 0x600); BADC(c[C1 + 1] = 0x400); BADC(c[C2 + 1] = 0x401); BADC(c[C3 + 1] = 0x402); BADC(c[C4 + 1] = 5; q[13].delta = 66); BADC(c[C4 + 1] = 5; c[C4 + 5] = 42); BADC(c[C4 + 1] = 5; c[C4 + 8] = 2); BADC(c[C4 + 1] = 5; c[C4 + 4] = 8);
	NEW(); c[C4 + 1] = 5; q[13].delta = 24; OK(!CHK(caps)); BADC(c[C4 + 1] = 5; q[13].delta = 20);		/* (40 bytes are read, 20 written from 4 on) */
	/* a split, in the middle of a chain: one record, or the lower and the upper halves, and the numbers of all of them are right */
#define SPLIT(v, h) do { NEW(); c[C4 + 1] = (v); memmove(q + 15, q + 14, 2 * sizeof *q); nq++; q[12].delta = 2; q[14] = (R){ C4 + 4, C, 3, h, 3 }; } while (0)
	for (int two = 0; two < 2; two++) {
		struct tg_op x[12]; u32 g[128], cp = two ? caps & ~TG_CAP_SPLIT : caps; SPLIT(0x206, 22); OK(!CHK(cp) && n.words == 120u + 8 * two && n.ops == 12 && n.copies == 5); for (int j = 0; j < (int)nq; j++) c[q[j].at] = tg_reloc_value(q + j, b, TG_SHADER_BASE(TG_MEMORY));
		OK(tg_build(c, W, g, at, 0x7d0000, x, cp) == 12 && x[11].val == 3u + two && g[96] == at + 416 && g[104] == at + 448 && g[104 + 3] == 0x400002 && g[104 + 2] == 0x400040 && g[104 + 5] == (1 << 16 | 40)); if (two) OK(g[105] == 0x205 && !g[108] && g[112] == at + 480 && g[113] == 0x605 && g[115] == 0x400016 && g[114] == 0x400040 && !g[116] && !g[120] && g[121] == 0); else OK(g[105] == 0x206 && g[108] == 0x400016 && !g[112] && g[113] == 0);
	}
#define BADS(h, ...) do { SPLIT(6, h); __VA_ARGS__; if (CHK(caps) != -EINVAL || CHK(caps & ~TG_CAP_SPLIT) != -EINVAL) { printf("allowed: split %s\n", #__VA_ARGS__); exit(1); } bad++; } while (0)
	BADS(20); BADS(66); BADS(46); BADS(22, c[C4 + 9] = 2); BADS(22, c[C4 + 1] = 0x406); BADS(22, q[14].delta = 65536 - 18); BADS(22, q[14].mode = 0); BADS(22, memmove(q + 14, q + 15, 2 * sizeof *q); nq--); SPLIT(6, 44); OK(!CHK(caps)); SPLIT(6, 104); OK(!CHK(caps)); SPLIT(6, 65536 - 20); OK(!CHK(caps)); OK(CHK(caps & ~TG_CAP_HALF) == -EINVAL && e == C4 + 1);
	/* random ones: tg_check() and tg_dma_add() have to agree, and the records have to be the same */
	for (u32 z = 0; z < 2000000; z++) {
#define NUM(n) (rand() % 12 ? (u32)rand() % (n) & ~1u : (u32[]){ 0, 1, 65534, 65535, 65536, (u32)rand() % (n) }[rand() % 6])
		u32 one[10] = { 5 | 10 << 16, (u32[]){ 0, 1, 2, 0x200, 0x202, 5, 0x205, 0x405, 0x605, 6, 0x206, 0x201, 3, 4, 7, 0x400, 0x602, 0x406 }[rand() % 8 ? rand() % 11 : rand() % 18], 0, 0, 0, NUM(600), rand() % 9 ? 1 + (u32)rand() % 30 : NUM(70000), NUM(1000), NUM(1000), NUM(1000) }, k = one[1] & 15, w[16], cp = rand() % 2 ? caps : caps & ~TG_CAP_SPLIT; int nr = 1, y, x; R r[3] = { { 2, C, rand() % 2, 2 * (rand() % 9000), 3 } };
		if (rand() % 4) one[5] &= ~3u, one[7] = (one[7] & ~3u) + (rand() % 8 ? one[5] / (k >= 5 ? 2 : 1) : 0), r[0].delta &= ~3u, one[8] &= rand() % 2 ? ~3u : ~0u;
		if (k == 1) one[4] = rand(), one[8] = one[9] = 0; else r[nr++] = (R){ 3, C, rand() % 2, 2 * (rand() % 9000), 3 };
		if (k == 1 || k == 2) ; else one[9] = 0;
		if (k == 2 || k == 6) r[nr++] = (R){ 4, C, rand() % 2, 2 * (rand() % 9000), 3 };
		if (k == 6 && rand() % 20 == 0) one[9] = 2;
		struct tg_bo_range far[2] = { { 0x1000000, 65536 }, { 0x8000000, 65536 } }; struct tg_dma_rec rec[2]; struct tg_dma_list l; u32 half = k == 2 ? one[5] / 2 : one[5], p = 0;
		x = tg_check(one, 10, r, nr, far, 2, &n, &e, cp); OK(!x || x == -EINVAL); for (int j = 0; j < nr; j++) if (r[j].delta + (u64)one[k == 6 && j == 2 ? 7 : 7 + j] * (one[6] - 1ull) + (k == 6 && j == 2 ? one[5] / 2 : j ? half : k >= 5 ? one[5] / 2 : one[5]) > 65536) p = 1;		/* (that one does not know the buffers) */
		for (int j = 0; j < nr; j++) one[r[j].at] = tg_reloc_value(r + j, far, 0);
		tg_dma_begin(&l, rec, 64, 2); l.split = cp & TG_CAP_SPLIT; y = tg_dma_add(&l, &(struct tg_dma_rect){ one[1], one[3], one[4], one[2], one[5], one[6], one[8], one[9], one[7] }); if (!x != (!y && !p)) { printf("tg_check %d at %u, tg_dma_add %d, outside %d:", x, e, y, p); for (int j = 0; j < 10; j++) printf(" %x", one[j]); printf("\n"); }
		OK(!x == (!y && !p)); same[!x]++; if (!x) { struct tg_op oo[3]; OK(tg_build(one, 10, w, 64, 0, oo, cp) == n.ops && oo[1].val == 64 && oo[2].val == (u32)l.n && n.words == 8u * l.n && !memcmp(w, rec, 32 * l.n)); }
	}
	OK(same[1] > 100000); printf("tg_job: copies: records and steps right, %d wrong ones refused, %d random ones allowed and %d refused, as tg_dma.c does\n", bad, same[1], same[0]);
#undef NEW
#undef CHK
}
int main(void)
{
	copies();
	int k = good(); OK(!chk(k)); OK(n.launches == 2);
	for (int j = 0; j < k; j++) cmds[rel[j].at] = tg_reloc_value(rel + j, bo, TG_SHADER_BASE(TG_MEMORY));
	OK(TG_SHADER_BASE(TG_WIDE_MEMORY) == 1u << 28); { struct tg_bo_range far[4]; memcpy(far, bo, sizeof far); far[3].addr = 0xFF40000; OK(tg_reloc_value(rel + 7, far, 1u << 28) == (0x1FF40000 + 512) / 2); far[3].addr = 0; }
	struct tg_op *ops = malloc(n.ops * sizeof *ops); u32 *desc = malloc(4 * TG_DESC_WORDS * n.launches), m = tg_build(cmds, 65, desc, 0x7f0000, 0x7d0000, ops, 0); OK(m == n.ops && n.words == 48);
	OK(desc[0] == 2 && desc[24] == 3 && desc[1] == 32 && desc[25] == 64 && desc[6] == 0x401000 / 4 && desc[30] == 0x402000 / 4 && desc[24 + 8 + 15] == 115 && desc[2] == 0x7d0000 / 4);
	struct fake f = { .k = 0 }; struct tg_io io = { .wr = wr, .rd = rd, .p = &f }; struct tg_run r = { ops, m, 0 }; int turns = 0; while (!tg_step(&r, &io)) OK(turns++ < 100);
	static const u32 want[][2] = { {0, 0}, {39, 0x7f0000 / 4}, {32, 1}, {38, 0x100000}, {32, 0}, {0, 5}, {0x1a, 0x90000}, {0x1b, 0x67}, {0x18, 0} };
	for (int j = 0; j < 9; j++) OK(f.log[j][0] == want[j][0] && f.log[j][1] == want[j][1]);
	OK(f.log[10][0] == 12 && f.log[10][1] == (0x800000 + 0x240000 + 512) / 2 && f.log[f.k - 2][1] == (36 << 16 | 0x10) && f.log[f.k - 1][1] == 8 && f.log[f.k - 3][1] == 4 && turns >= 6);
	/* a program that looks at its neighbours: 0x40 in register 0, in the list's word 8 the same; the flag behind it does not exist */
	for (int j = 0; j < 16; j++) {
		k = good(); cmds[39] = (u32)j; if (j & 4) { OK(chk(k) == -EINVAL); continue; }
		u32 w = (j & 1 ? 0x31 : 1) | (j & 2 ? 6 : 4) | (j & 8 ? 0x40 : 0), at = 0; static u32 d[256]; static struct tg_op o[256]; if (chk(k)) { OK(j & 1); continue; }
		u32 c = tg_build(cmds, 65, d, 0x7f0000, 0x7d0000, o, 0); for (u32 i = 1; i < c; i++) if (o[i].kind == TG_REG && !o[i].reg && o[i - 1].kind == TG_PROGRAM) { OK(o[i].val == w); at++; }
		OK(at == 1); tg_build(cmds, 65, d, 0x7f0000, 0x7d0000, o, TG_CAPS(1 << 20)); OK(d[48 + 8] == w);
	}
	k = good(); cmds[39] = 16; OK(chk(k) == -EINVAL);
	/* one thing wrong at a time */
#define BAD(...) do { k = good(); __VA_ARGS__; if (chk(k) != -EINVAL) { printf("allowed: %s\n", #__VA_ARGS__); exit(1); } bad++; } while (0)
	int bad = 0;
	BAD(k = 5); BAD(k = 1); BAD(cmds[0] = 3 | 19 << 16); BAD(cmds[0] = 1 | 18 << 16); BAD(cmds[0] = 1); BAD(cmds[38] = 2 | 28 << 16); BAD(cmds[2] = 0); BAD(cmds[2] = 993); BAD(cmds[2] = 241); BAD(cmds[2] = 8);
	BAD(rel[0].delta = 4100); BAD(rel[1].delta = 12288); BAD(rel[0].bo = 4); BAD(rel[0].mode = 1); BAD(rel[0].mode = 3); BAD(rel[2].at = 39); BAD(rel[3].delta = 896); BAD(rel[3].delta = 2048); BAD(rel[3].delta = 64); BAD(cmds[48] = 640 | 512 << 16); BAD(cmds[48] = 704 | 480 << 16; rel[3].delta = 768); BAD(rel[4].delta = 128); BAD(rel[5].delta += 32); BAD(bo[1].size -= 4096);
	BAD(cmds[44] = 0); BAD(cmds[44] = 41); BAD(cmds[39] = 1); BAD(cmds[39] = 4); BAD(cmds[45] = 1 << 16); BAD(cmds[48] = 1); BAD(cmds[47] = 0x69); BAD(cmds[47] = 0x12); BAD(bo[2].size -= 4);
	k = good(); rel[3].delta = 768; OK(!chk(k)); k = good(); rel[3].delta = 2048 * 448 + 1920; cmds[48] = 64 | 32 << 16; OK(!chk(k));	/* a part of the picture, up to its last byte */
	fixed = 1; BAD(rel[3].delta = 2048 * 448 + 1920; cmds[48] = 64 | 32 << 16); BAD(cmds[48] = 64 | 32 << 16; bo[1].size -= 4096); k = good(); OK(!chk(k)); fixed = 0;
	BAD(rel[4] = rel[3]); BAD(rel[6] = (R){ 47, C, 3, 0, 0 }); BAD(rel[8] = (R){ 65, C, 0, 0, 0 }; k = 9); BAD(rel[8] = (R){ 8192, 3, 0, 0, 0 }; k = 9); BAD(rel[8] = (R){ 0, 4, 0, 0, 0 }; k = 9);
	BAD(rel[6] = rel[7]; k = 7; cmds[46] = 5); BAD(rel[7].delta = 2);
	k = good(); rel[8] = (R){ 8191, 3, 1, 4, 1 }; OK(!chk(9));
	k = good(); memmove(rel + 6, rel + 7, sizeof *rel); OK(!chk(7));		/* (no texture) */
	/* the same job as one list: two launches and the pass; then the new commands: what is right, and one thing wrong at a time */
	k = good(); fixed = TG_CAPS(1 << 20); OK(!chk(k) && n.ops == 3 && n.words == 2 * 24 + 32); for (int j = 0; j < k; j++) cmds[rel[j].at] = tg_reloc_value(rel + j, bo, TG_SHADER_BASE(TG_MEMORY));
	desc = realloc(desc, 4 * n.words); OK(tg_build(cmds, 65, desc, 0x7f0000, 0x7d0000, ops, fixed) == 3 && ops[1].kind == TG_LIST && ops[2].kind == TG_WAIT_DONE);
	{ static const u32 p[] = { 5, 36 << 16, 0, 0, 0, 0, 0x100000, 0, 5, 0x90000, 0x67, 0x865, 3 << 16 | 31 << 8 | 7 << 4 | 9, 0, 0x540000 / 4, (0x540000 + 256 * 36) / 4 }; OK(desc[0] == 2 && desc[24] == 2 && desc[1] == 32); for (int j = 0; j < 16; j++) if (j != 6 && j != 12) OK(desc[48 + j] == p[j]); OK(desc[48 + 12] == (3 << 16 | 31 << 8 | 7 << 4 | 9)); }
	fixed = 0; {
		static u32 c[49 + 22 * 2 + 27]; static R q[16]; int nq = 0; const u32 caps = TG_CAPS(1 << 20), W = sizeof c / 4, V = 49, S = 71, D = 93;
#define NEW() do { memset(c, 0, sizeof c); nq = 0; good(); bo[0].size = 1 << 20; bo[3].size = 1 << 18; for (int j = 0; j < 48; j++) c[1 + j] = 1000 + j; c[0] = 4 | 49 << 16; c[V] = c[S] = 3 | 22 << 16; c[V + 2] = 512; c[S + 2] = 512; c[S + 3] = TINYGPU_DMA_PAIRS; \
		q[nq++] = (R){ V + 1, C, 0, 4096, 0 }; q[nq++] = (R){ V + 4, C, 3, 128, 0 }; q[nq++] = (R){ S + 1, C, 0, 8192, 0 }; q[nq++] = (R){ S + 4, C, 3, 32768, 0 }; q[nq++] = (R){ S + 5, C, 0, 65536, 0 }; q[nq++] = (R){ S + 9, C, 3, 512, 2 }; \
		c[D] = 2 | 27 << 16; c[D + 1] = 4; c[D + 6] = 512; c[D + 9] = 0x67; q[nq++] = (R){ D + 2, C, 0, 0, 0 }; q[nq++] = (R){ D + 3, C, 1, 0, 0 }; q[nq++] = (R){ D + 4, C, 0, 65536, 0 }; q[nq++] = (R){ D + 5, C, 3, 0, 0 }; } while (0)
#define CHK(k) tg_check(c, W, q, nq, bo, 4, &n, &err, k)
#define BAD2(...) do { NEW(); __VA_ARGS__; if (CHK(caps) != -EINVAL) { printf("allowed: %s\n", #__VA_ARGS__); exit(1); } bad++; } while (0)
		NEW(); OK(!CHK(caps) && n.launches == 2 && n.ops == 66 + 3 && n.words == 48 + 32); OK(CHK(0) == -EINVAL && CHK(TG_CAP_ONE_LIST) == -EINVAL); OK(!CHK(TG_CAP_ONCHIP) && n.ops == 66 + 3 + 32 && n.words == 48);
		OK(!CHK(caps)); for (int j = 0; j < nq; j++) c[q[j].at] = tg_reloc_value(q + j, bo, TG_SHADER_BASE(TG_MEMORY));
		struct tg_op *o = malloc(n.ops * sizeof *o); u32 *d = malloc(4 * n.words); OK(tg_build(c, W, d, 0x7f0000, 0x7d0000, o, caps) == n.ops);
		OK(o[0].reg == 0 && o[0].val == 5 && o[1].reg == 12 && !o[1].val && o[17].reg == 12 && o[17].val == 1000 && o[64].val == 1047 && !o[65].reg && !o[65].val && o[67].kind == TG_LIST);
		OK(d[1] == (512 | 512 << 16) && d[3] == (0x240000 + 128) / 4 - 8 && !d[4] && d[25] == (512 | 1024 << 16 | 1u << 31) && d[24 + 3] == (0x240000 + 32768) / 4 - 8 && d[24 + 4] == (0x400000 + 65536) / 4 && d[24 + 8 + 3] == (0x800000 + 0x240000 + 512) / 2 && d[48] == 5 && d[0] == 2 && d[24] == 2);
		free(o); free(d);
		BAD2(c[0] = 4 | 48 << 16); BAD2(c[V] = 3 | 19 << 16); BAD2(c[V + 2] = 8); BAD2(c[V + 2] = 528); BAD2(c[V + 2] = 992); BAD2(c[S + 2] = 528); BAD2(c[V + 3] = 2); BAD2(c[V + 5] = 8); BAD2(q[1].delta = 64); BAD2(q[4].delta = 65536 + 64); BAD2(q[1].delta = (1 << 18) - 512 * 32 + 128); BAD2(q[3].delta = (1 << 18) - 512 * 32 + 128);
		BAD2(q[4].delta = (1 << 20) - 512 * 128 + 128); BAD2(q[1].mode = 2); BAD2(memmove(q + 4, q + 5, 5 * sizeof *q); nq--); BAD2(memmove(q + 1, q + 2, 8 * sizeof *q); nq--); BAD2(c[D + 1] = 5); BAD2(c[D + 1] = 128); BAD2(c[D + 1] = 32); BAD2(c[D + 1] = 64); BAD2(c[D + 7] = 1 << 16); BAD2(c[0] = 1 | 49 << 16); BAD2(c[S + 3] = 0);
		NEW(); q[3].delta = (1 << 18) - 512 * 32; q[4].delta = (1 << 20) - 512 * 128; OK(!CHK(caps));
		/* no table before the pass */
		NEW(); for (int j = 0; j < nq; j++) q[j].at -= 49; OK(tg_check(c + 49, W - 49, q, nq, bo, 4, &n, &err, caps) == -EINVAL && err == D - 49 + 1); c[D + 1] = 0; OK(!tg_check(c + 49, W - 49, q, nq, bo, 4, &n, &err, caps) && n.ops == 3);
		/* groups: 1 .. 16 passes as one of the list's, each with its tiles and its program's number */
		for (int g = 1; g <= 17; g++) {
			static u32 e[17 * 27]; static R x[17 * 4]; int m = 0; const int K = TINYGPU_PASS_KEEP, M = TINYGPU_PASS_MORE, A = TINYGPU_PASS_DEPTH_ANEW;
#define GRP() do { NEW(); m = 0; for (int k = 0; k < g; k++) { memcpy(e + 27 * k, c + D, 27 * 4); e[27 * k + 1] = (k ? A : K) | (k < g - 1 ? M : 0); e[27 * k + 7] = g > 1 ? 0x1071u << 16 : 0; for (int j = nq - 4; j < nq; j++) { x[m] = q[j]; x[m].at += 27 * k - D; x[m].delta += j == nq - 4 && k & 1 ? 4096 : 0; m++; } } } while (0)
#define CHG() tg_check(e, 27 * g, x, m, bo, 4, &n, &err, caps)
			GRP(); OK((g == 17) == !!CHG()); if (g == 17) break;
			OK(n.words == 32u * g && n.ops == 3); for (int j = 0; j < m; j++) e[x[j].at] = tg_reloc_value(x + j, bo, TG_SHADER_BASE(TG_MEMORY));
			struct tg_op go[3]; u32 gd[16 * 32]; OK(tg_build(e, 27 * g, gd, 0x7f0000, 0x7d0000, go, caps) == 3 && gd[0] == (5u | (u32)(g - 1) << 8) && gd[12] >> 18 == 1);
			for (u32 k = 0; k < (u32)g; k++) OK(gd[32 * k + 7] == (g == 1 ? 0 : 0x1071u | (k ? 1 << 16 : 0) | (k & 1) << 20) && gd[32 * k + 4] == 0);
			OK(tg_check(e, 27 * g, x, 0, bo, 4, &n, &err, caps) == -EINVAL);
#define BADG(...) do { GRP(); __VA_ARGS__; if (CHG() != -EINVAL) { printf("allowed in a group of %d: %s\n", g, #__VA_ARGS__); exit(1); } bad++; } while (0)
			BADG(e[27 * g - 26] |= M); BADG(e[1] |= A); BADG(e[27 * g - 26] |= 128); GRP(); OK(tg_check(e, 27 * g, x, m, bo, 4, &n, &err, 0) == -EINVAL);
			if (g > 1) { BADG(e[27 + 1] |= K); BADG(e[27 + 10] = 64 | 32 << 16); BADG(x[5].delta += 4096); BADG(e[7] = 0x1017u << 16); BADG(e[7] = 0x0171u << 16 | 1u << 24); BADG(e[27] = 1 | 27 << 16); }
		}
		/* random ones */
		unsigned long ok = 0;
		for (u32 z = 0; z < 1000000; z++) {
			NEW();
			for (int e = 1 + rand() % 3; e; e--) switch (rand() % 4) {
				case 0: c[rand() % 5 ? 49 + rand() % (W - 49) : rand() % W] = rand() % 3 ? (u32)rand() % 70 * 16 : (u32)rand() << 1; break; case 1: q[rand() % nq].delta = 128 * (rand() % 9000); break; case 2: bo[rand() % 4].size = 4096 * (rand() % 300); break; case 3: c[(u32[]){ V, S, D }[rand() % 3] + 1 + rand() % 3] ^= 1u << rand() % 11; break; }
			u32 cp = (rand() % 8) | (rand() % 2 ? TG_CAP_COPY | TG_CAP_MERGE | TG_CAP_HALF | (rand() % 2 ? TG_CAP_SPLIT : 0) : 0), *cc = malloc(4 * W); memcpy(cc, c, 4 * W); R *qq = malloc(nq * sizeof *qq); memcpy(qq, q, nq * sizeof *qq);
			if (!tg_check(cc, W, qq, nq, bo, 4, &n, &err, cp)) {
				struct tg_op *o2 = malloc(n.ops * sizeof *o2); u32 *d2 = malloc(4 * n.words + 1), nd = 0; ok++; for (int j = 0; j < nq; j++) cc[qq[j].at] = tg_reloc_value(qq + j, bo, TG_SHADER_BASE(TG_MEMORY));
				OK(tg_build(cc, W, d2, 0, 0, o2, cp) == n.ops);
				while (nd < n.words) {		/* what the circuit will read and write lies in the buffers */
					u32 *e = d2 + nd; if (e[0] & 4) { nd += 32; continue; }
					if (e[1] >> 16) { u32 cnt = (e[1] >> 16 & 0x1fff) / (e[1] >> 31 ? 2 : 1), a = 4 * (e[3] + 8), b = 4 * e[4]; int in = 0, out = !e[4]; OK(cnt == (e[1] & 1023) && (!e[4] || cnt <= 512) && !(a & 127)); for (int j = 0; j < 4; j++) { in |= a >= bo[j].addr && a + 32 * cnt <= bo[j].addr + bo[j].size; out |= b >= bo[j].addr && b + 128 * cnt <= bo[j].addr + bo[j].size; } OK(in && out); }
					nd += 24;
				}
				free(o2); free(d2);
			} else OK(err < W || err < (u32)nq);
			free(cc); free(qq);
		}
		OK(ok > 1000); printf("tg_job: DMA launches, table, one list: right; %lu random jobs of them allowed\n", ok);
	}
	/* random */
	unsigned long pass = 0, all = 3000000; srand(1);
	for (unsigned long q = 0; q < all; q++) {
		u32 w = 1 + rand() % 65, *c = malloc(4 * w); int nr = good(); R *rr; memcpy(c, cmds, 4 * w);
		for (int e = rand() % 4; e; e--) switch (rand() % 5) {
			case 0: c[rand() % w] = rand() % 3 ? (u32)rand() % 70 : (u32)rand() << 1; break;
			case 1: ((u32 *)rel)[rand() % 32] ^= 1u << rand() % 32; break;
			case 2: nr = rand() % (nr + 1); break;
			case 3: bo[rand() % 4].size = 4096 * (rand() % 300); break;
			case 4: rel[rand() % 8].delta = 4 * (rand() % 5000); break; }
		rr = malloc(nr * sizeof *rr + 1); memcpy(rr, rel, nr * sizeof *rr);
		if (!tg_check(c, w, rr, nr, bo, 4, &n, &err, (q & 7) | (q & 8) << 3 | (q & 8) << 4)) {
			pass++;
			for (int j = 0; j < nr; j++) { OK(rr[j].delta < bo[rr[j].bo].size); if (rr[j].where == C) c[rr[j].at] = tg_reloc_value(rr + j, bo, TG_SHADER_BASE(TG_MEMORY)); else OK(rr[j].at < bo[rr[j].where].size / 4); }
			struct tg_op *o = malloc(n.ops * sizeof *o); u32 *d = malloc(4 * n.words + 1); OK(tg_build(c, w, d, 0, 0, o, q & 7) == n.ops); free(o); free(d);
		} else OK(err < 65 || err < (u32)nr);
		free(c); free(rr);
	}
	printf("tg_job: the frame's registers are right, %d wrong jobs refused, %lu random jobs (%lu allowed)\n", bad, all, pass); OK(pass > 1000);
	return 0;
}
