/* SPDX-License-Identifier: MIT */
/* A winsys whose GPU is driver/model, in this process: 256 MB, shared by all contexts. A job goes through the kernel driver's own check, relocations and register sequence (common/tg_job.c).
 * COPYs are done by the DMA's model (test/fake_dma.h); TGM_COPY: 0: as if there was no DMA, 1: one that only copies and fills, 3: one that merges too, 7: .. and takes halves, 15 (or not set): .. and splits in one go (programs see no difference).
 * TGM_IMPORT=1: buffers of somebody else (dma-bufs, vgem's) can be drawn into, for mesa/rects.c; not for the simulated circuit.
 * TINYGPU_DUMP=DIR: every job also goes to DIR/<number>: frame.hex, prog.hex, cmds.txt for the simulated circuit (syn/x138/vsim.sh), after.bin what the model made of the buffers: check_circuit.py. */
#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include "../common/tg_dma.h"
#include "../common/tg_job.h"
#include "../model/tg_model.h"
#include "../user/tg_draw.h"
#include "ws_model.h"

enum { MAXBO = 65536, OWN = 256 << 10 };
static u32 *mem; static struct tgm *gpu; static struct tg_bo_range obj[MAXBO]; static u32 order[MAXBO], nord; static pthread_mutex_t mx = PTHREAD_MUTEX_INITIALIZER; static u32 spare[MAXBO], nspare, nobj = 1;

static int create(struct tg_winsys *w, u32 size, u32 flags, struct tg_bo *b)
{
	u32 al = flags & TINYGPU_BO_SCANOUT ? 256 << 10 : 4096, at = 0, k, h; int r = -ENOSPC;

	(void)w; size = (size + 4095) & ~4095u; pthread_mutex_lock(&mx);
	for (k = 0; k <= nord; k++) {						/* the first gap that is large enough */
		u32 end = k < nord ? obj[order[k]].addr : TG_WIDE_MEMORY - OWN;

		at = (at + al - 1) & ~(al - 1);
		if (at + size <= end)
			break;
		at = k < nord ? obj[order[k]].addr + obj[order[k]].size : at;
	}
	if (size && k <= nord && (nspare || nobj < MAXBO)) {
		h = nspare ? spare[--nspare] : nobj++; memmove(order + k + 1, order + k, 4 * (nord - k)); order[k] = h; nord++;
		obj[h] = (struct tg_bo_range){ at, size }; *b = (struct tg_bo){ h, size, (char *)mem + at }; r = 0;
	}
	pthread_mutex_unlock(&mx); return r;
}
static struct { ino_t i; struct tg_bo b; } was[64]; static int nwas;			/* what was imported: it stays to the end */
static void destroy(struct tg_winsys *w, struct tg_bo *b)
{
	(void)w; pthread_mutex_lock(&mx);
	for (int k = 0; k < nwas; k++)
		if (was[k].b.handle == b->handle) {
			pthread_mutex_unlock(&mx); return;
		}
	for (u32 k = 0; k < nord; k++)
		if (order[k] == b->handle) {
			memmove(order + k, order + k + 1, 4 * (nord - k - 1)); nord--; spare[nspare++] = b->handle; break;
		}
	pthread_mutex_unlock(&mx);
}
static void hex(FILE *f, u32 at, u32 n) { fprintf(f, "@%x\n", at / 4); for (u32 j = 0; j < n / 4; j++) fprintf(f, "%08x\n", mem[at / 4 + j]); }
static FILE *dump(const char *d, u32 no, const char *name) { char s[600]; snprintf(s, sizeof s, "%s/%u", d, no); mkdir(d, 0777); mkdir(s, 0777); snprintf(s, sizeof s, "%s/%u/%s", d, no, name); return fopen(s, "w"); }
static FILE *tape; static u32 progs;
static void wr(void *p, u32 w, u32 v) { (void)p; tgm_wr(gpu, w, v);
	if (!tape) return;
	if (w < 32) fprintf(tape, "%02x %x\n", w, v);
	else if (w == TG_IO_CTRL(6)) fprintf(tape, "c %u\np %x\n", 100 + progs++, v);
	else if (w == TG_IO_CTRL(7)) fprintf(tape, "l %x\n", v);
}
static u32 rd(void *p) { (void)p; if (tape) fprintf(tape, "i\n"); return tgm_rd(gpu); }
static u8 *dma_at(u32 a) { static u8 none[4]; if (a < TG_WIDE_MEMORY) return (u8 *)mem + a; fprintf(stderr, "tinygpu: WRONG: the DMA at %x\n", a); return none; }
#define FM(a) dma_at(a)
#define FD_PRINT(...) fprintf(stderr, "tinygpu: WRONG: " __VA_ARGS__)
#include "../test/fake_dma.h"
static u32 dma_done;
static u32 dma_caps(void);
static int lists(void) { const char *m = getenv("TINYGPU_MORE"); return m && (u32)atoi(m) & TG_MORE_GROUPS; }	/* (a job is one list, as on the circuits since one16p) */
static int copy(void *p, u32 at) { (void)p; dma_done = fd_bad = 0; fd_no_split = !(dma_caps() & TG_CAP_SPLIT); for (; at && !fd_bad; dma_done++) at = fd_step(at); return 0; }
static int copied(void *p, u32 n) { (void)p; return !fd_bad && dma_done == n ? 1 : -EIO; }
static u32 dma_caps(void) { const char *s = getenv("TGM_COPY"); int c = getenv("TINYGPU_DUMP") ? 0 : s ? atoi(s) : 15; return (c & 1 ? TG_CAP_COPY : 0) | ((c & 3) == 3 ? TG_CAP_MERGE : 0) | ((c & 7) == 7 ? TG_CAP_HALF : 0) | ((c & 15) == 15 ? TG_CAP_SPLIT : 0); }	/* (the simulated circuit that takes a dump has no DMA) */
static int submit(struct tg_winsys *w, const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *rel, u32 nrel, const u32 *h, u32 nbo)
{
	struct tg_bo_range *bo = malloc(nbo * sizeof *bo + 1); u32 err, *c = malloc(4 * words); struct tg_op *ops = 0; struct tg_count n; struct tg_io io = { wr, rd, 0, copy, copied }; const u32 caps = dma_caps() | (lists() ? TG_CAPS(1u << 20) : 0); struct tg_run r; int e = -EINVAL; const char *say;

	(void)w; pthread_mutex_lock(&mx); memcpy(c, cmds, 4 * words);
	for (u32 j = 0; j < nbo; j++)
		bo[j] = obj[h[j]];
	if (tg_check(cmds, words, rel, nrel, bo, nbo, &n, &err, caps)) {
		fprintf(stderr, "tinygpu: the driver refuses the job at word %u\n", err); goto out;
	}
	if (n.words * 4 > 128 << 10) {
		e = -E2BIG; goto out;
	}
	for (u32 j = 0; j < nrel; j++)
		*(rel[j].where == TINYGPU_RELOC_CMDS ? c + rel[j].at : mem + bo[rel[j].where].addr / 4 + rel[j].at) = tg_reloc_value(rel + j, bo, TG_SHADER_BASE(TG_WIDE_MEMORY));
	ops = malloc(n.ops * sizeof *ops); r = (struct tg_run){ ops, tg_build(c, words, mem + (TG_WIDE_MEMORY - (128 << 10)) / 4, TG_WIDE_MEMORY - (128 << 10), TG_WIDE_MEMORY - (256 << 10), ops, caps), 0 };
	const char *d = getenv("TINYGPU_DUMP"); static u32 no;
	if (d) {
		FILE *f = dump(d, no, "frame.hex"); if (!f) goto out;
		for (u32 k = 0; k < nord; k++) hex(f, obj[order[k]].addr, obj[order[k]].size);
		hex(f, TG_WIDE_MEMORY - OWN, OWN); fclose(f); f = dump(d, no, "prog.hex"); hex(f, 0, 0); fprintf(f, "%08x\n", 0); fclose(f); tape = dump(d, no, "cmds.txt"); fprintf(tape, "c 0\n"); progs = 0;
	}
	e = tg_step(&r, &io) > 0 ? 0 : -EIO;
	if (d) {
		fprintf(tape, "c 1\n"); fclose(tape); tape = 0; FILE *f = dump(d, no++, "after.bin");
		for (u32 k = 0; k < nord; k++) { fwrite(&obj[order[k]], 8, 1, f); fwrite((char *)mem + obj[order[k]].addr, obj[order[k]].size, 1, f); }
		fclose(f);
	}
 say = tgm_error(gpu);
	if (say) {
		fprintf(stderr, "tinygpu: WRONG: %s\n", say); e = -EIO;
	}
out:
	pthread_mutex_unlock(&mx); free(bo); free(c); free(ops); return e;
}
static int finish(struct tg_winsys *w) { (void)w; return 0; }
/* a dma-buf: its pages take the place of the memory of a new buffer */
static int import(struct tg_winsys *w, int fd, struct tg_bo *b)
{
	static pthread_mutex_t one = PTHREAD_MUTEX_INITIALIZER; struct stat s; off_t size = lseek(fd, 0, SEEK_END); int r = -EINVAL;

	if (size <= 0 || fstat(fd, &s))
		return r;
	pthread_mutex_lock(&one);
	for (int k = 0; k < nwas && r; k++)
		if (was[k].i == s.st_ino)
			*b = was[k].b, r = 0;
	if (r && !(r = nwas == 64 ? -ENOSPC : create(w, size, TINYGPU_BO_SCANOUT, b))) {
		if (mmap(b->map, size, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED, fd, 0) == MAP_FAILED)
			r = -EINVAL, perror("tinygpu: import"), destroy(w, b);
		else
			pthread_mutex_lock(&mx), was[nwas].i = s.st_ino, was[nwas++].b = *b, pthread_mutex_unlock(&mx);
	}
	pthread_mutex_unlock(&one); b->map = NULL; return r;
}

struct tg_winsys *tg_winsys_model(void)
{
	static struct tg_winsys w = { create, destroy, submit, finish, NULL, 1024, 1024 }; const char *im = getenv("TGM_IMPORT"), *old = getenv("TINYGPU_OLD_SIZE"); w.import = im && atoi(im) && !getenv("TINYGPU_DUMP") ? import : NULL; if (old) w.max_w = 640, w.max_h = 480; const char *m = getenv("TINYGPU_MORE"); w.more = (m ? (u32)atoi(m) & (TG_MORE_FIELDS | TG_MORE_PIXELS | TG_MORE_LD2 | TG_MORE_ST2 | TG_MORE_LONG | TG_MORE_FUNCTIONS | TG_MORE_GROUPS) : 0) | TG_MORE_NEIGHBOURS | (dma_caps() & TG_CAP_COPY ? TG_MORE_COPY : 0) | (dma_caps() & TG_CAP_MERGE ? TG_MORE_MERGE : 0) | (dma_caps() & TG_CAP_HALF ? TG_MORE_HALF : 0);       /* (as the circuit whose size is fixed) */
  

	pthread_mutex_lock(&mx);
	if (!mem) {
		mem = mmap(0, TG_WIDE_MEMORY, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
		if (mem == MAP_FAILED) mem = 0; else gpu = tgm_new(mem, TG_WIDE_MEMORY, 0);
		if (mem && getenv("TINYGPU_DUMP")) { obj[nobj] = (struct tg_bo_range){ 0xBF000 * 4, 4096 }; order[nord++] = nobj++; }	/* (the simulation's bench, syn/x138/tb.v, puts a program of its own there) */
	}
	pthread_mutex_unlock(&mx); return mem ? &w : 0;
}
