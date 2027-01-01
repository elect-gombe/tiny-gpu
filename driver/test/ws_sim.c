/* A winsys whose GPU is the circuit itself, simulated (Verilator; the board's build of band_host_system.sv with DDR3 ports): the memory is an array here; a job goes through the kernel driver's own
 * check, relocations and register sequence (common/tg_job.c), which are written down for syn/x138/tb.v; then the simulator runs and the memory comes back.
 * TG_WIDE=1: a simulator with addresses of 26 bits (tb.MA): 256 MB, and the buffers lie scattered in them, many across a multiple of 8 MB.
 * The simulator "model": not the circuit but driver/model, in this process: the same picture, thousands of times faster, no cycles. Only there jobs may have COPYs (fake_dma.h does them; TGM_COPY: 0: no DMA, 1: one that only copies and fills, 3: .. and merges, 7: .. and takes halves, 15 or not set: .. and splits in one go). */
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../common/tg_dma.h"
#include "../common/tg_job.h"
#include "../model/tg_model.h"
#include "../user/tg_draw.h"
#include "ws_sim.h"

enum { HOLE = 0x2FC000, HOLE_N = 8192 };			/* (the bench puts its first program there) */
static u32 mem[TG_WIDE_MEMORY / 4], top, size_ = TG_MEMORY; static bool wide; static struct tg_bo_range obj[4096]; static u32 nobj = 1; static char dir[256], sim[256]; static u32 cycles; static int jobs, stray;
struct log { FILE *f; u32 prog; };

static int create(struct tg_winsys *w, u32 size, u32 flags, struct tg_bo *b)
{
	u32 al = flags & TINYGPU_BO_SCANOUT ? 256 << 10 : 4096, at;

	size = (size + 4095) & ~4095u; at = (top + al - 1) & ~(al - 1);
	if (at < HOLE + HOLE_N && at + size > HOLE)
		at = (HOLE + HOLE_N + al - 1) & ~(al - 1);
	for (u32 tries = 0; wide && tries < 10000; tries++) {
		static u32 x = 12345; u32 k; x = x * 1664525 + 1013904223; at = (x >> 4) % (size_ >> 12) << 12; if (x >> 31) at = (((x >> 4) % 31 + 1) << 23) - size / 2;
		at &= ~(al - 1); if (at + size > size_ - (192 << 10) || (at < HOLE + HOLE_N && at + size > HOLE)) continue;
		for (k = 1; k < nobj && (obj[k].addr >= at + size || obj[k].addr + obj[k].size <= at); k++) ;
		if (k == nobj) break;
	}
	if (at + size > size_ - (192 << 10) || nobj == 4096)
		return -ENOSPC;
	top = at + size; obj[nobj] = (struct tg_bo_range){ at, size }; *b = (struct tg_bo){ nobj++, size, (char *)mem + at }; if (wide) printf("buffer %u: %u KB at %.2f MB\n", nobj - 1, size >> 10, at / 1048576.);
	memset(b->map, 0xA5, size);				/* (what nobody wrote is no zero on the board either) */
	(void)w; return 0;
}
static void destroy(struct tg_winsys *w, struct tg_bo *b) { (void)w; if (b->handle == nobj - 1) { top = obj[b->handle].addr; nobj--; } }

static void wr(void *p, u32 w, u32 v)				/* the registers' writes, as tb.v's commands */
{
	struct log *l = p;

	if (w < 32) fprintf(l->f, "%02x %x\n", w, v);
	else if (w == TG_IO_CTRL(6)) fprintf(l->f, "c %u\np %x\n", 100 + l->prog++, v);
	else if (w == TG_IO_CTRL(7)) fprintf(l->f, "l %x\n", v);
	else if (w != TG_IO_CTRL(0)) abort();
}
static u32 rd(void *p) { fprintf(((struct log *)p)->f, "i\n"); return TG_ST_DONE; }

/* what the driver knows about the circuit: TG_LIST=0: one without passes in its lists */
static u32 dma_caps(void) { const char *s = getenv("TGM_COPY"); int c = strcmp(sim, "model") ? 0 : s ? atoi(s) : 15; return (c & 1 ? TG_CAP_COPY : 0) | ((c & 3) == 3 ? TG_CAP_MERGE : 0) | ((c & 7) == 7 ? TG_CAP_HALF : 0) | ((c & 15) == 15 ? TG_CAP_SPLIT : 0); }
static u32 caps(void) { const char *s = getenv("TG_LIST"); return (s && *s == '0' ? 0 : TG_CAPS(1 << 20)) | dma_caps(); }
static u8 *dma_at(u32 a) { static u8 none[4]; if (a < size_) return (u8 *)mem + a; printf("WRONG: the DMA at %x\n", a); stray = 1; return none; }
#define FM(a) dma_at(a)
#define FD_PRINT(...) printf("WRONG: " __VA_ARGS__)
#include "fake_dma.h"
static u32 dma_done;
static int copy(void *p, u32 at) { (void)p; dma_done = fd_bad = 0; fd_no_split = !(dma_caps() & TG_CAP_SPLIT); for (; at && !fd_bad; dma_done++) at = fd_step(at); return 0; }
static int copied(void *p, u32 n) { (void)p; return !fd_bad && dma_done == n ? 1 : -EIO; }

static struct tgm *model;
static void mwr(void *p, u32 w, u32 v) { (void)p; tgm_wr(model, w, v); }
static u32 mrd(void *p) { (void)p; return tgm_rd(model); }
static int submit(struct tg_winsys *w, const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *rel, u32 nrel, const u32 *h, u32 nbo)
{
	struct tg_bo_range *bo = malloc(nbo * sizeof *bo + 1); struct tg_count n; u32 err, *c = malloc(4 * words), *desc, at = 0; struct tg_op *ops; struct log l; char s[1200]; struct tg_io io = { .wr = wr, .rd = rd, .p = &l }; struct tg_run r; FILE *f;

	(void)w; memcpy(c, cmds, 4 * words);
	for (u32 j = 0; j < nbo; j++)
		bo[j] = obj[h[j]];
	if (tg_check(cmds, words, rel, nrel, bo, nbo, &n, &err, caps())) {
		printf("the driver refuses the job at word %u\n", err); return -EINVAL;
	}
	for (u32 j = 0; j < nrel; j++)
		if (rel[j].where == TINYGPU_RELOC_CMDS) c[rel[j].at] = tg_reloc_value(rel + j, bo, TG_SHADER_BASE(size_));
		else mem[bo[rel[j].where].addr / 4 + rel[j].at] = tg_reloc_value(rel + j, bo, TG_SHADER_BASE(size_));
	ops = malloc(n.ops * sizeof *ops); desc = mem + (size_ - (64 << 10)) / 4;
	if (n.words > 16384)
		return -E2BIG;
	r = (struct tg_run){ ops, tg_build(c, words, desc, size_ - (64 << 10), size_ - (192 << 10), ops, caps()), 0 };
	if (!strcmp(sim, "model")) {
		struct tg_io q = { mwr, mrd, 0, copy, copied }; const char *e;

		if (!model) model = tgm_new(mem, size_, 0);
		if (tg_step(&r, &q) != 1) abort();
		e = tgm_error(model); if (e) printf("WRONG: %s\n", e), stray = 1;
		jobs++; free(bo); free(c); free(ops); return 0;
	}
	snprintf(s, sizeof s, "%s/cmds.txt", dir); l.f = fopen(s, "w"); fprintf(l.f, "c 0\n");
	l.prog = 0; if (tg_step(&r, &io) != 1) abort();
	fprintf(l.f, "c 1\n"); fclose(l.f);
	snprintf(s, sizeof s, "%s/prog.hex", dir); f = fopen(s, "w"); for (int j = 0; j < 4; j++) fprintf(f, "%08x\n", mem[obj[1].addr / 4 + j]); fclose(f);
	snprintf(s, sizeof s, "%s/frame.hex", dir); f = fopen(s, "w");
	obj[0] = (struct tg_bo_range){ size_ - (192 << 10), 192 << 10 };		/* (the driver's own) */
	for (u32 k = 0; k < nobj; k++) { fprintf(f, "@%x\n", obj[k].addr / 4); for (u32 j = 0; j < obj[k].size / 4; j++) fprintf(f, "%08x\n", mem[obj[k].addr / 4 + j]); }
	fclose(f);
	snprintf(s, sizeof s, "cd %s && rm -f mem.hex fb.hex && %s > log%d.txt 2>&1", dir, sim, jobs++);
	if (system(s)) printf("(the simulator's return code is not 0)\n");
	snprintf(s, sizeof s, "%s/log%d.txt", dir, jobs - 1); f = fopen(s, "r"); u32 t0 = 0, t1 = 0, a, b;
	while (fgets(s, sizeof s, f)) if (sscanf(s, "MARK cycle=%u tag=%u", &a, &b) == 2) { if (b < 2) *(b ? &t1 : &t0) = a; else printf("  pass %u from %u\n", b - 100, a - t0); } else if (strstr(s, "TIMEOUT") || strstr(s, "RROR")) printf("%s", s);
	fclose(f); printf("job %d: %u launches, %u register steps, %u cycles\n", jobs - 1, n.launches, r.n, t1 - t0); cycles += t1 - t0;
	snprintf(s, sizeof s, "%s/mem.hex", dir); f = fopen(s, "r");
	if (!f) { printf("no memory came back\n"); return -EIO; }
	memset(mem, 0, size_);
	while (fgets(s, sizeof s, f)) if (*s == '@') at = strtoul(s + 1, 0, 16); else if (*s != '/' && *s != '\n' && at < size_ / 4) mem[at++] = strtoul(s, 0, 16); else at += *s != '/' && *s != '\n';
	fclose(f);
	for (u32 j = 0, k, bad = 0; j < size_ / 4; j++) {		/* nothing may have been written beside the buffers */
		if (!mem[j] || (j >= HOLE / 4 && j < (HOLE + HOLE_N) / 4)) continue;
		for (k = 0; k < nobj && (j < obj[k].addr / 4 || j >= (obj[k].addr + obj[k].size) / 4); k++) ;
		if (k == nobj && bad++ < 5) printf("WRONG: %08x written at %x, in no buffer\n", mem[j], 4 * j);
		if (k == nobj && bad == 1) stray = 1;
		if (k < nobj) j = (obj[k].addr + obj[k].size) / 4 - 1;
	}
	free(bo); free(c); free(ops); return 0;
}
static int finish(struct tg_winsys *w) { (void)w; return 0; }
int tg_sim_stray(void) { return stray; }
struct tg_winsys *tg_winsys_sim(const char *d, const char *s) { static struct tg_winsys w = { .create = create, .destroy = destroy, .submit = submit, .finish = finish }; if (getenv("TINYGPU_MORE")) w.more = atoi(getenv("TINYGPU_MORE")) & (3 | TG_MORE_LONG); if (getenv("TG_WIDE") && *getenv("TG_WIDE")) wide = true, size_ = TG_WIDE_MEMORY; snprintf(dir, sizeof dir, "%s", d); snprintf(sim, sizeof sim, "%s", s); w.more = (w.more & (3 | TG_MORE_LONG)) | TG_MORE_NEIGHBOURS | (dma_caps() & TG_CAP_COPY ? TG_MORE_COPY : 0) | (dma_caps() & TG_CAP_MERGE ? TG_MORE_MERGE : 0) | (dma_caps() & TG_CAP_HALF ? TG_MORE_HALF : 0); return &w; }
u32 tg_sim_cycles(void) { return cycles; }
