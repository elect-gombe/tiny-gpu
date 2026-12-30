/* tg_job.c: jobs that are right pass and give the registers of run_demo138.py's frame; each way to be wrong is refused;
 * random jobs never make the driver read past its arrays (built with -fsanitize) and what passes stays in its buffers. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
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
static int chk(int nr) { return tg_check(cmds, 65, rel, nr, bo, 4, &n, &err); }
struct fake { u32 log[256][2], k, busy; };
static void wr(void *p, u32 w, u32 v) { struct fake *f = p; OK(!f->busy); f->log[f->k][0] = w; f->log[f->k++][1] = v; if (w == 39 || (w == 1 && (v & 12))) f->busy = 3; }
static u32 rd(void *p) { struct fake *f = p; if (f->busy) { f->busy--; return 2; } return 32; }
int main(void)
{
	int k = good(); OK(!chk(k)); OK(n.launches == 2);
	for (int j = 0; j < k; j++) cmds[rel[j].at] = tg_reloc_value(rel + j, bo, TG_SHADER_BASE(TG_MEMORY));
	OK(TG_SHADER_BASE(TG_WIDE_MEMORY) == 1u << 28); { struct tg_bo_range far[4]; memcpy(far, bo, sizeof far); far[3].addr = 0xFF40000; OK(tg_reloc_value(rel + 7, far, 1u << 28) == (0x1FF40000 + 512) / 2); far[3].addr = 0; }
	struct tg_op *ops = malloc(n.ops * sizeof *ops); u32 *desc = malloc(4 * TG_DESC_WORDS * n.launches), m = tg_build(cmds, 65, desc, 0x7f0000, 0x7d0000, ops); OK(m == n.ops);
	OK(desc[0] == 2 && desc[24] == 3 && desc[1] == 32 && desc[25] == 64 && desc[6] == 0x401000 / 4 && desc[30] == 0x402000 / 4 && desc[24 + 8 + 15] == 115 && desc[2] == 0x7d0000 / 4);
	struct fake f = { .k = 0 }; struct tg_io io = { wr, rd, &f }; struct tg_run r = { ops, m, 0 }; int turns = 0; while (!tg_step(&r, &io)) OK(turns++ < 100);
	static const u32 want[][2] = { {0, 0}, {39, 0x7f0000 / 4}, {32, 1}, {38, 0x100000}, {32, 0}, {0, 5}, {0x1a, 0x90000}, {0x1b, 0x67}, {0x18, 0} };
	for (int j = 0; j < 9; j++) OK(f.log[j][0] == want[j][0] && f.log[j][1] == want[j][1]);
	OK(f.log[10][0] == 12 && f.log[10][1] == (0x800000 + 0x240000 + 512) / 2 && f.log[f.k - 2][1] == (36 << 16 | 0x10) && f.log[f.k - 1][1] == 8 && f.log[f.k - 3][1] == 4 && turns >= 6);
	/* one thing wrong at a time */
#define BAD(...) do { k = good(); __VA_ARGS__; if (chk(k) != -EINVAL) { printf("allowed: %s\n", #__VA_ARGS__); exit(1); } bad++; } while (0)
	int bad = 0;
	BAD(k = 5); BAD(k = 1); BAD(cmds[0] = 3 | 19 << 16); BAD(cmds[0] = 1 | 18 << 16); BAD(cmds[0] = 1); BAD(cmds[38] = 2 | 28 << 16); BAD(cmds[2] = 0); BAD(cmds[2] = 993);
	BAD(rel[0].delta = 4100); BAD(rel[1].delta = 12288); BAD(rel[0].bo = 4); BAD(rel[0].mode = 1); BAD(rel[0].mode = 3); BAD(rel[2].at = 39); BAD(rel[3].delta = 128); BAD(rel[4].delta = 128); BAD(rel[5].delta += 32); BAD(bo[1].size -= 4096);
	BAD(cmds[44] = 0); BAD(cmds[44] = 41); BAD(cmds[39] = 1); BAD(cmds[39] = 4); BAD(cmds[45] = 1 << 16); BAD(cmds[48] = 1); BAD(cmds[47] = 0x69); BAD(cmds[47] = 0x12); BAD(bo[2].size -= 4);
	BAD(rel[4] = rel[3]); BAD(rel[6] = (R){ 47, C, 3, 0, 0 }); BAD(rel[8] = (R){ 65, C, 0, 0, 0 }; k = 9); BAD(rel[8] = (R){ 8192, 3, 0, 0, 0 }; k = 9); BAD(rel[8] = (R){ 0, 4, 0, 0, 0 }; k = 9);
	BAD(rel[6] = rel[7]; k = 7; cmds[46] = 5); BAD(rel[7].delta = 2);
	k = good(); rel[8] = (R){ 8191, 3, 1, 4, 1 }; OK(!chk(9));
	k = good(); memmove(rel + 6, rel + 7, sizeof *rel); OK(!chk(7));		/* (no texture) */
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
		if (!tg_check(c, w, rr, nr, bo, 4, &n, &err)) {
			pass++;
			for (int j = 0; j < nr; j++) { OK(rr[j].delta < bo[rr[j].bo].size); if (rr[j].where == C) c[rr[j].at] = tg_reloc_value(rr + j, bo, TG_SHADER_BASE(TG_MEMORY)); else OK(rr[j].at < bo[rr[j].where].size / 4); }
			struct tg_op *o = malloc(n.ops * sizeof *o); u32 *d = malloc(4 * TG_DESC_WORDS * n.launches + 1); OK(tg_build(c, w, d, 0, 0, o) == n.ops); free(o); free(d);
		} else OK(err < 65 || err < (u32)nr);
		free(c); free(rr);
	}
	printf("tg_job: the frame's registers are right, %d wrong jobs refused, %lu random jobs (%lu allowed)\n", bad, all, pass); OK(pass > 1000);
	return 0;
}
