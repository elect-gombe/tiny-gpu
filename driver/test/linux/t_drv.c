/* SPDX-License-Identifier: MIT */
/* The driver through its ioctls, on the fake GPU: t_drv basic | chip | bad | evict | stress | kill | screen | hang | copy | copyhang | copyerr | late | nocopy [rounds] [seed] */
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <drm/drm.h>
#include <drm/drm_mode.h>
#include <drm/drm_fourcc.h>
#include "../../uapi/tinygpu_drm.h"
typedef uint32_t u32; typedef uint64_t u64;
static int fd, nbad; static u32 mem;				/* mem: the bytes for buffers */ static u32 seed = 12345;
static u32 rnd(u32 n) { seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return seed % n; }
#define OK(x) do { if (!(x)) { nbad++; if (nbad < 20) printf("WRONG %s:%d %s (errno %d)\n", __func__, __LINE__, #x, errno); } } while (0)
static int call(int f, unsigned long nr, void *a) { int r; do r = ioctl(f, nr, a); while (r < 0 && (errno == EINTR || errno == EAGAIN)); return r < 0 ? -errno : r; }
struct bo { u32 h, size, *p; };
static int mk(struct bo *b, u32 size, u32 flags) { struct drm_tinygpu_gem_create c = { .size = size, .flags = flags }; struct drm_tinygpu_gem_mmap m = { 0 }; int r = call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c); if (r) return r; b->h = m.handle = c.handle; b->size = c.size; r = call(fd, DRM_IOCTL_TINYGPU_GEM_MMAP, &m); if (r) return r; b->p = mmap(0, c.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, m.offset); return b->p == MAP_FAILED ? -errno : 0; }
static void rm(struct bo *b) { struct drm_gem_close c = { .handle = b->h }; munmap(b->p, b->size); OK(!call(fd, DRM_IOCTL_GEM_CLOSE, &c)); }

/* job: dst[k] = src[k] + add for n words */
struct job { u32 c[400]; struct drm_tinygpu_reloc r[48]; u32 b[12], nc, nr, nb; struct drm_tinygpu_submit s; };
static int use(struct job *j, struct bo *b) { for (u32 k = 0; k < j->nb; k++) if (j->b[k] == b->h) return k; j->b[j->nb] = b->h; return j->nb++; }
static struct bo code;
static void add(struct job *j, struct bo *d, u32 da, struct bo *s, u32 sa, u32 n, u32 v)
{
	u32 *c = j->c + j->nc, at = j->nc; int bc = use(j, &code), bd = use(j, d), bs = use(j, s); struct drm_tinygpu_reloc *r = j->r + j->nr;
	memset(c, 0, 76); c[0] = TINYGPU_CMD_LAUNCH | 19 << 16; c[2] = n; c[4] = v; c[6] = 0x7467666b;
	r[0] = (struct drm_tinygpu_reloc){ at + 1, TINYGPU_RELOC_CMDS, bc, 0, TINYGPU_RELOC_WORD }; r[1] = (struct drm_tinygpu_reloc){ at + 3, TINYGPU_RELOC_CMDS, bd, 4 * da, TINYGPU_RELOC_BYTE }; r[2] = (struct drm_tinygpu_reloc){ at + 5, TINYGPU_RELOC_CMDS, bs, 4 * sa, TINYGPU_RELOC_BYTE };
	j->nc += 19; j->nr += 3;
}
static int go(struct job *j) { j->s.cmds = (uintptr_t)j->c; j->s.relocs = (uintptr_t)j->r; j->s.bos = (uintptr_t)j->b; j->s.cmd_words = j->nc; j->s.reloc_count = j->nr; j->s.bo_count = j->nb; return call(fd, DRM_IOCTL_TINYGPU_SUBMIT, &j->s); }
static int wt(u64 q, long long ns) { struct drm_tinygpu_wait w = { q, ns }; return call(fd, DRM_IOCTL_TINYGPU_WAIT, &w); }
#define SEC 1000000000ll

static void basic(void)
{
	struct drm_tinygpu_info i = { 0 }; struct bo a, b; static struct job j; long long t; u64 last = 0; memset(&j, 0, sizeof j);
	OK(!call(fd, DRM_IOCTL_TINYGPU_INFO, &i)); printf("info: %u bytes, %u threads, %u x %u, %u\n", i.memory, i.threads, i.width, i.height, i.stride); OK( i.threads == 32);
	OK(!mk(&a, 4 * 992, 0)); OK(!mk(&b, 100000, 0)); OK(b.size == 102400); for (u32 k = 0; k < b.size / 4; k++) if (b.p[k]) { OK(!"new memory is not zero"); break; }
	for (int k = 0; k < 992; k++) a.p[k] = k * k;
	add(&j, &b, 100, &a, 0, 992, 7); add(&j, &b, 2000, &b, 100, 992, 1);			/* two launches in one list, the second takes the first one's results */
	j.r[j.nr++] = (struct drm_tinygpu_reloc){ 5, use(&j, &b), use(&j, &a), 64, TINYGPU_RELOC_BYTE }; j.r[j.nr++] = (struct drm_tinygpu_reloc){ 6, use(&j, &b), use(&j, &a), 0, TINYGPU_RELOC_HALF };
	OK(!go(&j)); OK(j.s.seqno); OK(!wt(j.s.seqno, SEC)); for (int k = 0; k < 992; k++) if (b.p[100 + k] != (u32)k * k + 7 || b.p[2000 + k] != (u32)k * k + 8) { OK(!"results"); break; }
	OK(b.p[5] - 64 == 2 * b.p[6] && b.p[5] >= (mem > 8 << 20 ? 1u << 28 : 8u << 20) && b.p[5] < (mem > 8 << 20 ? 1u << 28 : 8u << 20) + mem); OK(!b.p[99] && !b.p[1092]);
	t = now_us(); for (int k = 0; k < 1000; k++) { memset(&j, 0, sizeof j); add(&j, &b, 0, &b, 0, 992, 1); if (!k) memset(b.p, 0, 4 * 992); OK(!go(&j)); OK(j.s.seqno == last + 1 || !last); last = j.s.seqno; }		/* 1000 one behind the other on the same words */
	OK(!wt(last, 20 * SEC)); OK(b.p[0] == 1000 && b.p[991] == 1000); t = now_us() - t; printf("1000 jobs in %d ms\n", (int)(t / 1000));
	{ struct drm_syncobj_create s = { 0 }; struct drm_syncobj_wait w = { 0 }; struct drm_syncobj_destroy d = { 0 }; u32 h; OK(!call(fd, DRM_IOCTL_SYNCOBJ_CREATE, &s)); h = d.handle = s.handle; memset(&j, 0, sizeof j); add(&j, &b, 0, &b, 0, 992, 1); j.s.out_sync = h; OK(!go(&j)); memset(&j, 0, sizeof j); add(&j, &b, 0, &b, 0, 992, 1); j.s.in_sync = h; j.s.out_sync = h; OK(!go(&j));
	  w.handles = (uintptr_t)&h; w.count_handles = 1; w.timeout_nsec = now_us() * 1000 + 5 * SEC; OK(!call(fd, DRM_IOCTL_SYNCOBJ_WAIT, &w)); OK(b.p[0] == 1002); OK(!call(fd, DRM_IOCTL_SYNCOBJ_DESTROY, &d)); }
	memset(&j, 0, sizeof j); add(&j, &b, 0, &b, 0, 992, 1); OK(!go(&j)); rm(&b); rm(&a); OK(!wt(j.s.seqno, SEC));		/* (its buffers are given back while it runs) */
	/* a pass, and one more in the same job */
	struct bo f; u32 *c = j.c; OK(!mk(&f, 2048 * 480 * 2, TINYGPU_BO_SCANOUT)); OK(!mk(&a, 4096, 0)); memset(&j, 0, sizeof j); memset(f.p, 0x11, f.size); j.nb = 3; j.b[0] = f.h; j.b[1] = a.h; j.b[2] = code.h; a.p[0] = 0x80007fff;
	for (int k = 0; k < 2; k++, c += 27) { c[0] = TINYGPU_CMD_PASS | 27 << 16; c[6] = 1; c[7] = k ? 0x5a5a : 0x2121; c[9] = 0x66; u32 at = 27 * k; struct drm_tinygpu_reloc q[4] = { { at + 2, 0xffff, 2, 0, 0 }, { at + 3, 0xffff, 0, k * 2048 * 480, 0 }, { at + 4, 0xffff, 1, 256, 0 }, { at + 5, 0xffff, 1, 0, 0 } }; memcpy(j.r + 4 * k, q, sizeof q); } j.nc = 54; j.nr = 8;
	OK(!go(&j)); OK(!wt(j.s.seqno, SEC)); OK(f.p[0] == 0x21212121 && f.p[319] == 0x21212121 && f.p[320] == 0x11111111 && f.p[512 * 479 + 319] == 0x21212121 && f.p[512 * 480] == 0x5a5a5a5a && f.p[512 * 959 + 319] == 0x5a5a5a5a); rm(&f); rm(&a);
}

static void bad(int more)
{
	static struct job g, j; struct bo a; struct drm_tinygpu_gem_create c; struct drm_tinygpu_gem_mmap m = { .handle = 999 }; int r;
	OK(!mk(&a, 8192, 0)); add(&g, &a, 0, &a, 1024, 992, 1);
#define NO(want, ...) do { j = g; __VA_ARGS__; r = go(&j); if (r != (want)) { nbad++; printf("WRONG bad:%d %s: %d\n", __LINE__, #__VA_ARGS__, r); } } while (0)
	NO(0, ); NO(-EINVAL, j.s.flags = 1); NO(-EINVAL, j.nc = 0); NO(-EINVAL, j.nc = 65537); NO(-EINVAL, j.nr = 262145); NO(-EINVAL, j.nb = 0); NO(-EINVAL, j.nb = 1025); NO(-ENOENT, j.b[1] = 777); NO(-ENOENT, j.b[0] = 0); NO(-EINVAL, j.b[1] = j.b[0]);
	NO(-EINVAL, j.c[2] = 993); NO(-EINVAL, j.c[2] = 241); NO(-EINVAL, j.c[2] = 0); NO(-EINVAL, j.c[0] = 3 | 19 << 16); NO(-EINVAL, j.c[0] = 5 | 19 << 16); NO(-EINVAL, j.c[0] = 1); NO(-EINVAL, j.nc = 18); NO(-EINVAL, j.r[1].delta = 8193); NO(-EINVAL, j.r[1].bo = 9); NO(-EINVAL, j.r[1].where = 5); NO(-EINVAL, j.r[1].at = 19); NO(-EINVAL, j.r[1].mode = 3); NO(-EINVAL, j.r[0].delta = 4); NO(-EINVAL, j.nr = 0);
	NO(-ENOENT, j.s.in_sync = 55); NO(-ENOENT, j.s.out_sync = 55);
	for (int k = 0; k < 3; k++) { j = g; j.s.cmds = k == 0 ? 0xfffff000u : (uintptr_t)j.c; j.s.relocs = k == 1 ? 16 : (uintptr_t)j.r; j.s.bos = k == 2 ? 0xffffffff00000000ull : (uintptr_t)j.b; j.s.cmd_words = j.nc; j.s.reloc_count = j.nr; j.s.bo_count = j.nb; r = call(fd, DRM_IOCTL_TINYGPU_SUBMIT, &j.s); OK(r == -EFAULT); }
	c = (struct drm_tinygpu_gem_create){ .size = 0 }; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL); c.size = mem + 4096; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL); c.size = 0xffffffff; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL); c = (struct drm_tinygpu_gem_create){ .size = 4096, .flags = 8 }; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL); c = (struct drm_tinygpu_gem_create){ .size = 4096, .pad = 1 }; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL);
	OK(call(fd, DRM_IOCTL_TINYGPU_GEM_MMAP, &m) == -ENOENT); OK(wt(1ull << 40, SEC) == -EINVAL); OK(wt(1, -1) == -EINVAL); OK(!wt(0, 0)); j = g; OK(!go(&j)); r = wt(j.s.seqno, 0); OK(!r || r == -ETIME); OK(!wt(j.s.seqno, SEC));
	/* buffers that can not all be there at the same time */
	struct bo b[4]; j = g; for (int k = 0; k < 4; k++) { OK(!mk(b + k, mem / 8 * 3, 0)); j.b[j.nb++] = b[k].h; } r = go(&j); OK(r == -ENOMEM || r == -ENOSPC); j = g; OK(!go(&j)); OK(!wt(j.s.seqno, SEC)); for (int k = 0; k < 4; k++) rm(b + k); rm(&a);
	/* anything at all in the words: refused or done, never more */
	OK(!mk(&a, 65536, 0)); int yes = 0; for (int k = 0; k < 20000 * more; k++) { j = g; j.b[1] = a.h; for (u32 q = 1 + rnd(3); q--;) { u32 v = rnd(4) ? rnd(70000) : rnd(2) ? ~rnd(100) : 1u << rnd(32); switch (rnd(4)) { case 0: j.c[rnd(j.nc)] = v; break; case 1: ((u32 *)j.r)[rnd(j.nr * 4)] = v; break; case 2: j.b[rnd(2)] = rnd(6); break; default: j.r[rnd(3)].delta = v & ~3u; } } j.c[6] = 0; r = go(&j); yes += !r; OK(!r || r == -EINVAL || r == -ENOENT); if (r && r != -EINVAL && r != -ENOENT) break; }
	printf("%d random jobs, %d of them done\n", 20000 * more, yes); OK(!wt(j.s.seqno, 20 * SEC)); rm(&a);
}

/* a COPY without anything in between: flags, rows of a picture; second: a fill's number or, with a merge, where in s */
static int can;				/* INFO_COPY, INFO_MERGE, INFO_HALF */
static void cop(struct job *j, u32 flags, struct bo *d, u32 da, u32 dp, struct bo *s, u32 sa, u32 sp, u32 second, u32 row, u32 rows)
{
	u32 *c = j->c + j->nc, at = j->nc, bd = use(j, d), bs = s ? use(j, s) : 0; memset(c, 0, 4 * TINYGPU_C_WORDS); c[0] = TINYGPU_CMD_COPY | TINYGPU_C_WORDS << 16; c[TINYGPU_C_FLAGS] = flags; c[TINYGPU_C_ROW] = row; c[TINYGPU_C_ROWS] = rows; c[TINYGPU_C_DST_PITCH] = dp;
	j->r[j->nr++] = (struct drm_tinygpu_reloc){ at + TINYGPU_C_DST, TINYGPU_RELOC_CMDS, bd, da, TINYGPU_RELOC_PLACE };
	if (s) { j->r[j->nr++] = (struct drm_tinygpu_reloc){ at + TINYGPU_C_SRC, TINYGPU_RELOC_CMDS, bs, sa, TINYGPU_RELOC_PLACE }; c[TINYGPU_C_SRC_PITCH] = sp; } else c[TINYGPU_C_SECOND] = second;
	if ((flags & 15) == TINYGPU_COPY_MERGE) { j->r[j->nr++] = (struct drm_tinygpu_reloc){ at + TINYGPU_C_SECOND, TINYGPU_RELOC_CMDS, bs, second, TINYGPU_RELOC_PLACE }; c[TINYGPU_C_SECOND_PITCH] = sp; }
	j->nc += TINYGPU_C_WORDS;
}

/* more buffers than fit, used in turn, by n rounds: what is in them has to survive being moved out and in */
static int evict(int nb, u32 maxsize, int rounds, int slow)
{
	struct bo b[12]; static u32 want[12][8]; static struct job j; u64 last = 0;
	for (int k = 0; k < nb; k++) { OK(!mk(b + k, 40000 + rnd(maxsize - 40000), 0)); for (int q = 0; q < 8; q++) { want[k][q] = rnd(1u << 30); for (int w = 0; w < 992; w++) b[k].p[1000 * q + w] = want[k][q] + w; b[k].p[b[k].size / 4 - 1] = k; } }
	for (int r = 0; r < rounds; r++) {
		memset(&j, 0, sizeof j);
		for (int q = 1 + rnd(2); q--;) { int d = rnd(nb), s = rnd(nb), x = rnd(8), y = rnd(8); u32 v = rnd(1000); if (can && (d != s || x != y) && rnd(2)) v = 0, cop(&j, 0, b + d, 4000 * x, 496, b + s, 4000 * y, 496, 0, 496, 8); else add(&j, b + d, 1000 * x, b + s, 1000 * y, 992, v); want[d][x] = want[s][y] + v; }
		int e = go(&j); OK(!e); if (e) break; last = j.s.seqno;
		if (rnd(slow) == 0) { int k = rnd(nb), x = rnd(8), w = rnd(992); OK(!wt(last, 60 * SEC)); OK(b[k].p[1000 * x + w] == want[k][x] + w); want[k][x] = rnd(1u << 30); for (w = 0; w < 992; w++) b[k].p[1000 * x + w] = want[k][x] + w; }	/* (the CPU's turn; the page may have moved) */
	}
	OK(!wt(last, 60 * SEC)); for (int k = 0; k < nb; k++) { int e = 0; for (int q = 0; q < 8; q++) for (int w = 0; w < 992; w++) e += b[k].p[1000 * q + w] != want[k][q] + w; OK(!e); OK(b[k].p[b[k].size / 4 - 1] == (u32)k); rm(b + k); }
	return nbad;
}

/* the commands of the shared memory; what a job leaves is checked, and that a buffer that stays needs its relocations only once */
static void put(struct job *j, u32 at, struct bo *b, u32 delta, u32 mode) { int k = use(j, b); j->r[j->nr++] = (struct drm_tinygpu_reloc){ at, TINYGPU_RELOC_CMDS, k, delta, mode }; }
static void dma(struct job *j, struct bo *in, u32 at, struct bo *out, u32 to, u32 n, u32 v)
{
	u32 *c = j->c + j->nc, w = j->nc; memset(c, 0, 4 * TINYGPU_D_WORDS); c[0] = TINYGPU_CMD_LAUNCH_DMA | TINYGPU_D_WORDS << 16; c[TINYGPU_D_THREADS] = n; c[TINYGPU_D_FLAGS] = out ? TINYGPU_DMA_PAIRS : 0; c[TINYGPU_D_CONST + 1] = v;
	put(j, w + TINYGPU_D_PROG, &code, 0, TINYGPU_RELOC_WORD); put(j, w + TINYGPU_D_INPUT, in, at, TINYGPU_RELOC_WORD); if (out) put(j, w + TINYGPU_D_OUTPUT, out, to, TINYGPU_RELOC_WORD); j->nc += TINYGPU_D_WORDS;
}
static void picture(struct job *j, struct bo *f, struct bo *rec, u32 colour, u32 flags)
{
	u32 *c = j->c + j->nc, w = j->nc; memset(c, 0, 4 * TINYGPU_P_WORDS); c[0] = TINYGPU_CMD_PASS | TINYGPU_P_WORDS << 16; c[TINYGPU_P_FLAGS] = flags; c[TINYGPU_P_PAIRS] = 512; c[TINYGPU_P_CLEAR] = colour; c[TINYGPU_P_TEXSIZE] = 0x66;
	put(j, w + TINYGPU_P_PROG, &code, 0, 0); put(j, w + TINYGPU_P_FB, f, 0, 0); put(j, w + TINYGPU_P_RECORDS, rec, 0, 0); put(j, w + TINYGPU_P_YTABLE, rec, 65536, 0); j->nc += TINYGPU_P_WORDS;
}
static void chip(int rounds)
{
	struct drm_tinygpu_info i = { 0 }; struct bo in, out, f, st, big[8], x; static struct job j; int e, k; long long t; OK(!call(fd, DRM_IOCTL_TINYGPU_INFO, &i)); printf("features: %x\n", i.features); OK(i.features & TINYGPU_INFO_STAYS);
	if (!(i.features & TINYGPU_INFO_DMA)) { OK(!mk(&in, 32768, 0)); memset(&j, 0, sizeof j); dma(&j, &in, 0, 0, 0, 16, 0); OK(go(&j) == -EINVAL); rm(&in); return; }
	OK(!mk(&in, 65536, 0)); OK(!mk(&out, 65536 + 4096, 0)); OK(!mk(&f, 2048 * 480, TINYGPU_BO_SCANOUT)); OK(!mk(&st, 8192, TINYGPU_BO_STAYS)); for (k = 0; k < 16384; k++) in.p[k] = k * 7;
	for (int r = 0; r < rounds && !nbad; r++) {			/* table, vertices, pairs, picture, pairs, a plain launch, picture: in this order, and all of it */
		memset(&j, 0, sizeof j); j.c[0] = TINYGPU_CMD_TABLE | TINYGPU_T_WORDS << 16; j.nc = TINYGPU_T_WORDS; memset(out.p, 0, out.size); memset(f.p, 0, f.size);
		dma(&j, &in, 0, 0, 0, 512, 0); dma(&j, &in, 32768, &out, 0, 512, r); picture(&j, &f, &out, 0x1111 * (1 + r % 15), TINYGPU_PASS_SHORT_RECORDS); dma(&j, &in, 128, &out, 128 * 16, 16, 3); add(&j, &out, 16384, &out, 0, 992, 5); picture(&j, &f, &out, 0x2222, 0);
		OK(!go(&j)); OK(!wt(j.s.seqno, 5 * SEC)); OK(f.p[0] == 0x22222222 && f.p[512 * 479 + 319] == 0x22222222 && !f.p[320]);
		for (k = e = 0; k < 512 * 32 && k < (65536 + 4096) / 4; k++) { int q = k / 32; e += out.p[k] != (q >= 16 && q < 32 ? (u32)(32 + 8 * (q - 16) + k % 8) * 7 + 3 : (u32)(8192 + 8 * q + k % 8) * 7 + r); } OK(!e);
		for (k = e = 0; k < 992; k++) e += out.p[16384 + k] != out.p[k] + 5; OK(!e);
	}
	/* an address written into a buffer that stays is right as long as that buffer lives, whatever is moved around it */
	memset(&j, 0, sizeof j); add(&j, &st, 1024, &st, 1024, 992, 0); j.r[j.nr++] = (struct drm_tinygpu_reloc){ 5, use(&j, &st), use(&j, &st), 64, TINYGPU_RELOC_BYTE }; OK(!go(&j)); OK(!wt(j.s.seqno, SEC)); u32 a = st.p[5]; OK(a);
	OK(!evict(8, mem / 200 * 30, 30, 4)); st.p[5] = 0; st.p[7] = 77; memset(&j, 0, sizeof j); add(&j, &st, 1024, &st, 1024, 992, 0); j.r[j.nr++] = (struct drm_tinygpu_reloc){ 5, use(&j, &st), use(&j, &st), 64, TINYGPU_RELOC_BYTE }; OK(!go(&j)); OK(!wt(j.s.seqno, SEC)); OK(st.p[5] == a && st.p[7] == 77);
	/* no more than half may stay; after they are freed there is room again. (4 of 1/6: the 4th is too much; "st" is there too) */
	for (int r = 0; r < 3; r++) {
		for (k = 0; k < 4; k++) { OK(!mk(big + k, mem / 6, TINYGPU_BO_STAYS)); memset(&j, 0, sizeof j); add(&j, big + k, 0, &in, 0, 992, k); e = go(&j); OK(k < 2 ? !e : k == 3 ? e == -ENOSPC : 1); } OK(!mk(&x, 8192, 0)); memset(&j, 0, sizeof j); add(&j, &x, 0, &in, 0, 992, 9); OK(!go(&j)); OK(!wt(j.s.seqno, SEC)); OK(x.p[3] == 30); OK(big[1].p[3] == 22); rm(&x); for (k = 0; k < 4; k++) rm(big + k);
	}
	OK(!evict(6, mem / 200 * 60, 40, 4));
	/* the same work, many times: how long a job takes the driver */
	t = now_us(); for (k = 0; k < 200; k++) { memset(&j, 0, sizeof j); dma(&j, &in, 0, 0, 0, 512, 0); dma(&j, &in, 0, &out, 0, 512, 1); picture(&j, &f, &out, 0x1111, 0); OK(!go(&j)); OK(!wt(j.s.seqno, SEC)); } printf("a launch, a launch, a picture: %d us a job\n", (int)((now_us() - t) / 200));
	rm(&in); rm(&out); rm(&f); rm(&st);
}

static u32 num(const char *f) { char b[32]; int d = open(f, O_RDONLY), n = read(d, b, 31); close(d); b[n > 0 ? n : 0] = 0; { u32 v = 0; for (char *q = b; *q >= '0' && *q <= '9'; q++) v = v * 10 + *q - '0'; return v; } }
/* the pointer: the driver puts it into the frame that is shown, and has to leave every frame as it was. px: the two frames, first[k]: what the program wrote there */
typedef unsigned short u16;
static u16 first[2][512 * 480 * 2];
static int not_as_first(u32 *px, int k, int x, int y, int w, int h)		/* pixels outside of this rectangle that are not what the program wrote */
{
	int n = 0; u16 *p = (u16 *)px; for (int j = 0; j < 480; j++) for (int i = 0; i < 640; i++) if (!(i >= x && i < x + w && j >= y && j < y + h)) n += p[1024 * j + i] != first[k][1024 * j + i]; return n;
}
static int near(int a, int half) { int d = a - 2 * half; return d >= -2 && d <= 2; }
static void pointer(int c, u32 crtc, u32 *fb, u32 **px)
{
	struct drm_mode_create_dumb d = { .width = 64, .height = 64, .bpp = 32 }; struct drm_mode_map_dumb m = { 0 }; u32 *a; struct drm_mode_cursor2 q = { .flags = DRM_MODE_CURSOR_BO | DRM_MODE_CURSOR_MOVE, .crtc_id = crtc, .x = 100, .y = 50, .width = 64, .height = 64 }; int now = 0; u16 *p;
	for (int k = 0; k < 2; k++) memcpy(first[k], px[k], sizeof first[k]);
	OK(!call(c, DRM_IOCTL_MODE_CREATE_DUMB, &d)); m.handle = q.handle = d.handle; OK(!call(c, DRM_IOCTL_MODE_MAP_DUMB, &m)); a = mmap(0, d.size, 3, MAP_SHARED, c, m.offset); memset(a, 0, d.size);
	for (int j = 0; j < 20; j++) for (int i = 0; i < 12; i++) a[d.pitch / 4 * (j + 2) + i + 3] = i == 11 ? 0x80000000 : 0xffff8000;	/* 12 x 20 at 3, 2: orange, the last column black by half */
	OK(!call(c, DRM_IOCTL_MODE_CURSOR2, &q)); nap_us(60000); p = (u16 *)px[0]; OK(p[1024 * 52 + 103] == 0xfc00); OK(p[1024 * 71 + 113] == 0xfc00); u16 v = first[0][1024 * 60 + 114], w = p[1024 * 60 + 114]; OK(near(v >> 11, w >> 11) && near(v >> 5 & 63, w >> 5 & 63) && near(v & 31, w & 31)); OK(!not_as_first(px[0], 0, 103, 52, 12, 20)); OK(!not_as_first(px[1], 1, 0, 0, 0, 0));
	for (int k = 0; k < 150 && !nbad; k++) {	/* moves (over the edges too) and new frames, in any order */
		if (rnd(3)) { q.flags = DRM_MODE_CURSOR_MOVE; q.x = (int)rnd(720) - 60; q.y = (int)rnd(560) - 60; OK(!call(c, DRM_IOCTL_MODE_CURSOR2, &q)); }
		if (rnd(3)) { struct drm_mode_crtc_page_flip f = { .crtc_id = crtc, .fb_id = fb[now ^= 1], .flags = DRM_MODE_PAGE_FLIP_EVENT }; struct drm_event_vblank e; int r = call(c, DRM_IOCTL_MODE_PAGE_FLIP, &f); if (r == -EBUSY) { now ^= 1; nap_us(20000); continue; } OK(!r); OK(read(c, &e, sizeof e) == sizeof e); OK(!not_as_first(px[now ^ 1], now ^ 1, 0, 0, 0, 0)); OK(!not_as_first(px[now], now, q.x + 3, q.y + 2, 12, 20)); }
		else { nap_us(40000); OK(!not_as_first(px[now], now, q.x + 3, q.y + 2, 12, 20)); p = (u16 *)px[now]; if (q.x + 3 >= 0 && q.x + 3 < 640 && q.y + 2 >= 0 && q.y + 2 < 480) OK(p[1024 * (q.y + 2) + q.x + 3] == 0xfc00); }
	}
	q.flags = DRM_MODE_CURSOR_BO; q.handle = 0; OK(!call(c, DRM_IOCTL_MODE_CURSOR2, &q)); nap_us(60000); for (int k = 0; k < 2; k++) OK(!not_as_first(px[k], k, 0, 0, 0, 0)); munmap(a, d.size);
	if (now) { struct drm_mode_crtc_page_flip f = { .crtc_id = crtc, .fb_id = fb[0], .flags = DRM_MODE_PAGE_FLIP_EVENT }; struct drm_event_vblank e; OK(!call(c, DRM_IOCTL_MODE_PAGE_FLIP, &f)); OK(read(c, &e, sizeof e) == sizeof e); }
	printf("the pointer: %s\n", nbad ? "WRONG" : "right");
}

static void screen(void)
{
	int c = open("/dev/dri/card0", O_RDWR), old = fd; struct drm_mode_card_res r = { 0 }; u32 cr[4], co[4], en[4], fbs[4], conn, crtc; struct drm_mode_get_connector g = { 0 }; struct drm_mode_modeinfo mo[4]; struct drm_mode_create_dumb d[2]; u32 fb[2], *px[2]; struct drm_mode_crtc s = { 0 }; long long t;
	OK(c >= 0); fd = c; r.crtc_id_ptr = (uintptr_t)cr; r.connector_id_ptr = (uintptr_t)co; r.encoder_id_ptr = (uintptr_t)en; r.fb_id_ptr = (uintptr_t)fbs; r.count_crtcs = r.count_connectors = r.count_encoders = r.count_fbs = 4; OK(!call(c, DRM_IOCTL_MODE_GETRESOURCES, &r)); OK(r.count_crtcs == 1 && r.count_connectors == 1); crtc = cr[0]; conn = co[0];
	g.connector_id = conn; OK(!call(c, DRM_IOCTL_MODE_GETCONNECTOR, &g)); OK(g.count_modes == 1); g.modes_ptr = (uintptr_t)mo; g.count_props = g.count_encoders = 0; g.count_modes = 1; OK(!call(c, DRM_IOCTL_MODE_GETCONNECTOR, &g)); printf("screen: %s, connected %u, %u x %u\n", mo[0].name, g.connection, mo[0].hdisplay, mo[0].vdisplay);
	for (int k = 0; k < 2; k++) { d[k] = (struct drm_mode_create_dumb){ .width = 640, .height = 480, .bpp = 16 }; OK(!call(c, DRM_IOCTL_MODE_CREATE_DUMB, d + k)); OK(d[k].pitch == 2048); struct drm_mode_map_dumb m = { .handle = d[k].handle }; OK(!call(c, DRM_IOCTL_MODE_MAP_DUMB, &m)); px[k] = mmap(0, d[k].size, 3, MAP_SHARED, c, m.offset); for (u32 q = 0; q < d[k].size / 4; q++) px[k][q] = k ? 0xffff0000 : q;
		struct drm_mode_fb_cmd2 f = { .width = 640, .height = 480, .pixel_format = DRM_FORMAT_RGB565, .handles = { d[k].handle }, .pitches = { 2048 } }; OK(!call(c, DRM_IOCTL_MODE_ADDFB2, &f)); fb[k] = f.fb_id; f.pixel_format = DRM_FORMAT_XRGB8888; OK(call(c, DRM_IOCTL_MODE_ADDFB2, &f) < 0); }
	s.crtc_id = crtc; s.fb_id = fb[0]; s.set_connectors_ptr = (uintptr_t)&conn; s.count_connectors = 1; s.mode = mo[0]; s.mode_valid = 1; OK(!call(c, DRM_IOCTL_MODE_SETCRTC, &s)); u32 s0 = num("/sys/kernel/debug/tinygpu_fake/show"), s1; OK(mem > 8 << 20 ? s0 >> 31 : s0 & 32); OK((s0 & (mem > 8 << 20 ? 0x7fffffff : 31)) < mem >> 18); t = now_us();
	for (int k = 1; k <= 30; k++) { struct drm_mode_crtc_page_flip p = { .crtc_id = crtc, .fb_id = fb[k & 1], .flags = DRM_MODE_PAGE_FLIP_EVENT, .user_data = k }; struct drm_event_vblank e = { 0 }; OK(!call(c, DRM_IOCTL_MODE_PAGE_FLIP, &p)); OK(read(c, &e, sizeof e) == sizeof e); OK(e.base.type == DRM_EVENT_FLIP_COMPLETE && e.user_data == (u32)k); s1 = num("/sys/kernel/debug/tinygpu_fake/show"); OK((s1 == s0) == !(k & 1)); }
	t = now_us() - t; printf("30 frames shown in %d ms (500 is right), the buffers' places %u and %u\n", (int)(t / 1000), s0 & 0x7fffffdf, s1 & 0x7fffffdf); OK(t > 450000 && t < 900000);
	pointer(c, crtc, fb, px);
	/* the frame on the screen can not be moved away, however much else is wanted */
	fd = old; evict(8, mem / 20 * 3, 60, 4); OK(px[0][12345] == 12345); s.fb_id = 0; s.count_connectors = 0; s.mode_valid = 0; OK(!call(c, DRM_IOCTL_MODE_SETCRTC, &s)); for (int k = 0; k < 2; k++) { OK(!call(c, DRM_IOCTL_MODE_RMFB, fb + k)); munmap(px[k], d[k].size); } close(c);
}

/* random jobs of launches, copies of each kind, and pictures, against the same by the CPU; the last word of each buffer is nobody's */
static u32 red(u32 v) { return (v & 0xff00ff00) | (v >> 16 & 255) | (v & 255) << 16; }
static void copies(int rounds)
{
	static struct job j; struct bo b[3], f, rec; static u32 w[3][16384]; u32 made[7] = { 0 }; long long t; int fd2 = open("/sys/module/tinygpu/parameters/late_copies", O_RDONLY); OK(fd2 >= 0); close(fd2); OK((can & 3) == 3);
	for (int k = 0; k < 3; k++) { OK(!mk(b + k, 65536, 0)); for (int q = 0; q < 16384; q++) b[k].p[q] = w[k][q] = rnd(~0u); } OK(!mk(&f, 2048 * 480, TINYGPU_BO_SCANOUT)); OK(!mk(&rec, 65536 + 4096, 0)); t = now_us();
	for (int r = 0; r < rounds && nbad < 5; r++) {
		memset(&j, 0, sizeof j); int pic = 0;
		for (int q = 1 + rnd(9); q--;) {
			/* all numbers in words. What is read and what is written: in different halves of the buffers */
			int d = rnd(3), s = rnd(3), kind = rnd(can & 4 ? 9 : 7); u32 v = rnd(~0u), rows = 1 + rnd(30), n = 1 + rnd(60), dp = n + rnd(40), sp = n + rnd(40), most = rows * (dp > sp ? dp : sp), up = 8192 * rnd(2), lo = 8192 - up, da = up + rnd(8191 - most), sa = lo + rnd(8191 - most), sw = rnd(2) ? TINYGPU_COPY_SWAP : 0;
			if (kind < 2) {
				n = 16 * (1 + rnd(62)); da = up + rnd(7000); sa = lo + rnd(7000); add(&j, b + d, da, b + s, sa, n, v); made[0]++;
				for (u32 x = 0; x < n; x++) w[d][da + x] = w[s][sa + x] + v;
			} else if (kind == 2) {
				cop(&j, TINYGPU_COPY_FILL, b + d, 4 * da, 4 * dp, 0, 0, 0, v, 4 * n, rows); made[1]++;
				for (u32 y = 0; y < rows; y++) for (u32 x = 0; x < n; x++) w[d][da + y * dp + x] = v;
			} else if (kind < 5) {
				cop(&j, sw, b + d, 4 * da, 4 * dp, b + s, 4 * sa, 4 * sp, 0, 4 * n, rows); made[2]++;
				for (u32 y = 0; y < rows; y++) for (u32 x = 0; x < n; x++) { u32 q = w[s][sa + y * sp + x]; w[d][da + y * dp + x] = sw ? red(q) : q; }
			} else if (kind == 5) {				/* two pictures of 16 bits, anywhere in their half */
				u32 so = lo + rnd(8191 - most); u16 *p = (u16 *)w[s]; cop(&j, TINYGPU_COPY_MERGE | sw, b + d, 4 * da, 4 * dp, b + s, 4 * sa + 2, 2 * sp, 4 * so, 4 * n, rows); made[3]++;
				for (u32 y = 0; y < rows; y++) for (u32 x = 0; x < n; x++) { u32 q = p[2 * sa + 1 + y * sp + x] | (u32)p[2 * so + y * sp + x] << 16; w[d][da + y * dp + x] = sw ? red(q) : q; }
			} else if (kind == 7) {				/* one half of each pixel, to 16-bit places without gaps in the words: n pixels */
				u32 hi = rnd(2), to = 2 * da + rnd(2), hp = n + rnd(n); u16 *p = (u16 *)w[d]; cop(&j, TINYGPU_COPY_HALF | sw | (hi ? TINYGPU_COPY_UPPER : 0), b + d, 2 * to, 2 * hp, b + s, 4 * sa, 4 * sp, 0, 4 * n, rows); made[5]++;
				for (u32 y = 0; y < rows; y++) for (u32 x = 0; x < n; x++) { u32 q = w[s][sa + y * sp + x]; if (sw) q = red(q); p[to + y * hp + x] = hi ? q >> 16 : q; }
			} else if (kind == 8) {				/* both halves, the upper ones to any buffer: behind the lower ones */
				int o = rnd(3); u32 to = 2 * up + rnd(1000), hp = n + rnd(n), uo = to + rows * hp + rnd(1000); u16 *p = (u16 *)w[d], *h = (u16 *)w[o]; cop(&j, TINYGPU_COPY_SPLIT | sw, b + d, 2 * to, 2 * hp, b + s, 4 * sa, 4 * sp, 0, 4 * n, rows); u32 bo = use(&j, b + o); j.r[j.nr++] = (struct drm_tinygpu_reloc){ j.nc - TINYGPU_C_WORDS + TINYGPU_C_SECOND, TINYGPU_RELOC_CMDS, bo, 2 * uo, TINYGPU_RELOC_PLACE }; made[6]++;
				for (u32 y = 0; y < rows; y++) for (u32 x = 0; x < n; x++) { u32 q = w[s][sa + y * sp + x]; if (sw) q = red(q); p[to + y * hp + x] = q; h[uo + y * hp + x] = q >> 16; }
			} else {					/* a picture and at once a piece of it */
				u32 col = 0x0101 * (1 + rnd(200)); picture(&j, &f, &rec, col, 0); pic = 1; cop(&j, 0, b + d, 4 * da, 4 * dp, &f, 2048 * 100 + 64, 2048, 0, 4 * n, rows); made[4]++;
				for (u32 y = 0; y < rows; y++) for (u32 x = 0; x < n; x++) w[d][da + y * dp + x] = col << 16 | col;
			}
			if (j.nc > 300 || j.nr > 40) break;
		}
		int e = go(&j); OK(!e); if (e) break; if (rnd(3) == 0 || r == rounds - 1 || pic) { OK(!wt(j.s.seqno, 20 * SEC)); for (int k = 0; k < 3; k++) if (memcmp(b[k].p, w[k], 65536)) { OK(!"a buffer"); memcpy(w[k], b[k].p, 65536); } }
	}
	printf("copies (%d): %u launches, %u fills, %u copies, %u merges, %u halves, %u splits, %u of a picture in %d jobs, %d ms\n", can, made[0], made[1], made[2], made[3], made[5], made[6], made[4], rounds, (int)((now_us() - t) / 1000)); OK(num("/sys/module/tgdma/parameters/fake_bad") == 0); for (int k = 0; k < 3; k++) rm(b + k); rm(&f); rm(&rec);
	/* what is refused */
	struct bo a; OK(!mk(&a, 8192, 0)); static struct job g; memset(&g, 0, sizeof g); cop(&g, 0, &a, 0, 128, &a, 4096, 128, 0, 64, 8);
#define NO2(want, ...) do { j = g; __VA_ARGS__; int r = go(&j); if (r != (want)) { nbad++; printf("WRONG copies:%d %s: %d\n", __LINE__, #__VA_ARGS__, r); } } while (0)
	NO2(0, ); NO2(-EINVAL, j.c[5] = 0); NO2(-EINVAL, j.c[5] = 65536); NO2(-EINVAL, j.c[5] = 63); NO2(-EINVAL, j.c[6] = 0); NO2(-EINVAL, j.c[6] = 64); NO2(-EINVAL, j.c[1] = 7); NO2(-EINVAL, j.c[1] = 0x201; j.nr = 1); NO2(-EINVAL, j.c[4] = 1); NO2(-EINVAL, j.r[0].mode = 0); NO2(-EINVAL, j.r[1].delta = 1001); NO2(-EINVAL, j.r[1].delta = 512); NO2(-EINVAL, j.nr = 1); NO2(-EINVAL, j.c[7] = 32); NO2(-EINVAL, j.c[0] = 5 | 9 << 16); NO2(0, j.r[1].delta = 1022); NO2(0, j.c[8] = 0);
	NO2(can & 4 ? 0 : -EINVAL, j.c[1] = TINYGPU_COPY_HALF | TINYGPU_COPY_UPPER | TINYGPU_COPY_SWAP); NO2(-EINVAL, j.c[1] = TINYGPU_COPY_UPPER); NO2(-EINVAL, j.c[1] = TINYGPU_COPY_HALF; j.r[1].delta = 4098); NO2(-EINVAL, j.c[1] = TINYGPU_COPY_SPLIT);	/* (no place for the upper ones) */
	OK(!wt(j.s.seqno, SEC)); rm(&a);
}

/* a chain that hangs, or ends with an error: that job fails, those behind it are right */
static void copyfail(const char *par)
{
	char s[64]; strcpy(s, "/sys/module/tgdma/parameters/"); strcat(s, par); int f = open(s, O_WRONLY); OK(f >= 0);
	for (int k = 0; k < 3; k++) { static struct job j; struct bo a; OK(!mk(&a, 8192, 0)); a.p[1024] = 5; a.p[0] = 1; memset(&j, 0, sizeof j); add(&j, &a, 16, &a, 1024, 16, 1); cop(&j, 0, &a, 0, 64, &a, 4096, 64, 0, 64, 1); cop(&j, 0, &a, 64, 64, &a, 4096, 64, 0, 64, 1); write(f, "1", 1); OK(!go(&j)); u64 q = j.s.seqno; OK(wt(q, 30 * SEC) == -EIO); write(f, "0", 1); OK(!go(&j)); OK(!wt(j.s.seqno, SEC)); OK(a.p[0] == 5 && a.p[16] == 5); rm(&a); basic(); }
	close(f);
}

static void hang(void)
{
	static struct job j; struct bo a; int f = open("/sys/module/tinygpu/parameters/fake_hang", O_WRONLY); OK(!mk(&a, 8192, 0)); write(f, "1", 1); add(&j, &a, 0, &a, 1024, 992, 1); OK(!go(&j)); u64 q = j.s.seqno; int r = go(&j); OK(!r || r == -EIO); OK(wt(q, 30 * SEC) == -EIO); OK(go(&j) == -EIO); rm(&a); write(f, "0", 1); close(f);
}

static void hang2(void)		/* a circuit with the reset: the job that hangs fails, those behind it are right */
{
	int f = open("/sys/module/tinygpu/parameters/fake_hang", O_WRONLY);

	for (int k = 0; k < 3; k++) { static struct job j; struct bo a; memset(&j, 0, sizeof j); OK(!mk(&a, 8192, 0)); write(f, "1", 1); add(&j, &a, 0, &a, 1024, 992, 1); OK(!go(&j)); OK(wt(j.s.seqno, 30 * SEC) == -EIO); write(f, "0", 1); rm(&a); basic(); }
	close(f);
}

int main(int n, char **v)
{
	const char *t = n > 1 ? v[1] : "basic"; int m = n > 2 ? atoi(v[2]) : 0, k, pid[16]; u32 sd = n > 3 ? atoi(v[3]) : 1; seed = 12344 + sd * 7919;
	fd = open("/dev/dri/renderD128", O_RDWR); if (fd < 0) { printf("no device: %d\n", errno); return 1; } OK(!mk(&code, 4096, TINYGPU_BO_PROGRAM)); { struct drm_tinygpu_info i = { 0 }; OK(!call(fd, DRM_IOCTL_TINYGPU_INFO, &i)); mem = i.memory; can = (i.features & TINYGPU_INFO_COPY ? 1 : 0) | (i.features & TINYGPU_INFO_MERGE ? 2 : 0) | (i.features & TINYGPU_INFO_HALF ? 4 : 0); }
	if (!strcmp(t, "nocopy")) { static struct job j; struct bo a; OK(!can); OK(!mk(&a, 8192, 0)); cop(&j, 0, &a, 0, 64, &a, 4096, 64, 0, 64, 1); OK(go(&j) == -EINVAL); rm(&a); }
	if (!strcmp(t, "late")) { u32 l = num("/sys/module/tinygpu/parameters/late_copies"); printf("copies seen by the timer: %u\n", l); OK(l > 10); }
	if (!strcmp(t, "basic")) basic(); else if (!strcmp(t, "bad")) bad(m ? m : 1); else if (!strcmp(t, "evict")) evict(12, mem / 200 * 39, m ? m : 300, 4); else if (!strcmp(t, "screen")) screen(); else if (!strcmp(t, "hang")) hang(); else if (!strcmp(t, "hang2")) hang2(); else if (!strcmp(t, "copy")) copies(m ? m : 200); else if (!strcmp(t, "copyhang")) copyfail("fake_hang"); else if (!strcmp(t, "copyerr")) copyfail("fake_err"); else if (!strcmp(t, "chip")) chip(m ? m : 20);
	else if (!strcmp(t, "stress") || !strcmp(t, "kill")) { int kl = t[0] == 'k', np = kl ? 6 : 5; for (k = 0; k < np; k++) if (!(pid[k] = fork())) { fd = open("/dev/dri/renderD128", O_RDWR); seed = 77 + 1000 * k + 104729 * sd; OK(!mk(&code, 4096, TINYGPU_BO_PROGRAM)); do evict(4, mem / 8, m ? m : 100, 5); while (kl && !nbad); exit(nbad != 0); }
		for (k = 0; k < np; k++) { if (kl) { nap_us(300000); kill(pid[k], 9); } int r = child(pid[k]); if (r != (kl ? 1009 : 0)) { nbad++; printf("child %d: %d\n", k, r); } } if (kl) basic(); }
	if (!strcmp(t, "memory")) { printf("memory: %u KB\n", mem >> 10); OK(mem >> 10 == (u32)m); }
	printf("RESULT %s: %s, the fake saw %u launches, %u passes, %u bad things, addresses up to %u KB\n", t, nbad ? "WRONG" : "right", num("/sys/kernel/debug/tinygpu_fake/launches"), num("/sys/kernel/debug/tinygpu_fake/passes"), num("/sys/kernel/debug/tinygpu_fake/bad"), num("/sys/kernel/debug/tinygpu_fake/top") >> 10);
	return nbad != 0;
}
