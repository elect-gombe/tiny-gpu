/* SPDX-License-Identifier: MIT */
/* The driver through its ioctls, on the fake GPU: t_drv basic | bad | evict | stress | kill | screen | hang [rounds] [seed] */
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
struct job { u32 c[19 * 8]; struct drm_tinygpu_reloc r[8 * 3 + 4]; u32 b[12], nc, nr, nb; struct drm_tinygpu_submit s; };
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
	struct drm_tinygpu_info i = { 0 }; struct bo a, b; static struct job j; long long t; u64 last = 0;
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
	NO(-EINVAL, j.c[2] = 993); NO(-EINVAL, j.c[2] = 0); NO(-EINVAL, j.c[0] = 3 | 19 << 16); NO(-EINVAL, j.c[0] = 1); NO(-EINVAL, j.nc = 18); NO(-EINVAL, j.r[1].delta = 8193); NO(-EINVAL, j.r[1].bo = 9); NO(-EINVAL, j.r[1].where = 5); NO(-EINVAL, j.r[1].at = 19); NO(-EINVAL, j.r[1].mode = 3); NO(-EINVAL, j.r[0].delta = 4); NO(-EINVAL, j.nr = 0);
	NO(-ENOENT, j.s.in_sync = 55); NO(-ENOENT, j.s.out_sync = 55);
	for (int k = 0; k < 3; k++) { j = g; j.s.cmds = k == 0 ? 0xfffff000u : (uintptr_t)j.c; j.s.relocs = k == 1 ? 16 : (uintptr_t)j.r; j.s.bos = k == 2 ? 0xffffffff00000000ull : (uintptr_t)j.b; j.s.cmd_words = j.nc; j.s.reloc_count = j.nr; j.s.bo_count = j.nb; r = call(fd, DRM_IOCTL_TINYGPU_SUBMIT, &j.s); OK(r == -EFAULT); }
	c = (struct drm_tinygpu_gem_create){ .size = 0 }; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL); c.size = mem + 4096; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL); c.size = 0xffffffff; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL); c = (struct drm_tinygpu_gem_create){ .size = 4096, .flags = 4 }; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL); c = (struct drm_tinygpu_gem_create){ .size = 4096, .pad = 1 }; OK(call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c) == -EINVAL);
	OK(call(fd, DRM_IOCTL_TINYGPU_GEM_MMAP, &m) == -ENOENT); OK(wt(1ull << 40, SEC) == -EINVAL); OK(wt(1, -1) == -EINVAL); OK(!wt(0, 0)); j = g; OK(!go(&j)); r = wt(j.s.seqno, 0); OK(!r || r == -ETIME); OK(!wt(j.s.seqno, SEC));
	/* buffers that can not all be there at the same time */
	struct bo b[4]; j = g; for (int k = 0; k < 4; k++) { OK(!mk(b + k, mem / 8 * 3, 0)); j.b[j.nb++] = b[k].h; } r = go(&j); OK(r == -ENOMEM || r == -ENOSPC); j = g; OK(!go(&j)); OK(!wt(j.s.seqno, SEC)); for (int k = 0; k < 4; k++) rm(b + k); rm(&a);
	/* anything at all in the words: refused or done, never more */
	OK(!mk(&a, 65536, 0)); int yes = 0; for (int k = 0; k < 20000 * more; k++) { j = g; j.b[1] = a.h; for (u32 q = 1 + rnd(3); q--;) { u32 v = rnd(4) ? rnd(70000) : rnd(2) ? ~rnd(100) : 1u << rnd(32); switch (rnd(4)) { case 0: j.c[rnd(j.nc)] = v; break; case 1: ((u32 *)j.r)[rnd(j.nr * 4)] = v; break; case 2: j.b[rnd(2)] = rnd(6); break; default: j.r[rnd(3)].delta = v & ~3u; } } j.c[6] = 0; r = go(&j); yes += !r; OK(!r || r == -EINVAL || r == -ENOENT); if (r && r != -EINVAL && r != -ENOENT) break; }
	printf("%d random jobs, %d of them done\n", 20000 * more, yes); OK(!wt(j.s.seqno, 20 * SEC)); rm(&a);
}

/* more buffers than fit, used in turn, by n rounds: what is in them has to survive being moved out and in */
static int evict(int nb, u32 maxsize, int rounds, int slow)
{
	struct bo b[12]; static u32 want[12][8]; static struct job j; u64 last = 0;
	for (int k = 0; k < nb; k++) { OK(!mk(b + k, 40000 + rnd(maxsize - 40000), 0)); for (int q = 0; q < 8; q++) { want[k][q] = rnd(1u << 30); for (int w = 0; w < 992; w++) b[k].p[1000 * q + w] = want[k][q] + w; b[k].p[b[k].size / 4 - 1] = k; } }
	for (int r = 0; r < rounds; r++) {
		memset(&j, 0, sizeof j);
		for (int q = 1 + rnd(2); q--;) { int d = rnd(nb), s = rnd(nb), x = rnd(8), y = rnd(8); u32 v = rnd(1000); add(&j, b + d, 1000 * x, b + s, 1000 * y, 992, v); want[d][x] = want[s][y] + v; }
		int e = go(&j); OK(!e); if (e) break; last = j.s.seqno;
		if (rnd(slow) == 0) { int k = rnd(nb), x = rnd(8), w = rnd(992); OK(!wt(last, 60 * SEC)); OK(b[k].p[1000 * x + w] == want[k][x] + w); want[k][x] = rnd(1u << 30); for (w = 0; w < 992; w++) b[k].p[1000 * x + w] = want[k][x] + w; }	/* (the CPU's turn; the page may have moved) */
	}
	OK(!wt(last, 60 * SEC)); for (int k = 0; k < nb; k++) { int e = 0; for (int q = 0; q < 8; q++) for (int w = 0; w < 992; w++) e += b[k].p[1000 * q + w] != want[k][q] + w; OK(!e); OK(b[k].p[b[k].size / 4 - 1] == (u32)k); rm(b + k); }
	return nbad;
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

static void hang(void)
{
	static struct job j; struct bo a; int f = open("/sys/module/tinygpu/parameters/fake_hang", O_WRONLY); OK(!mk(&a, 8192, 0)); write(f, "1", 1); add(&j, &a, 0, &a, 1024, 992, 1); OK(!go(&j)); u64 q = j.s.seqno; int r = go(&j); OK(!r || r == -EIO); OK(wt(q, 30 * SEC) == -EIO); OK(go(&j) == -EIO); rm(&a); write(f, "0", 1); close(f);
}

int main(int n, char **v)
{
	const char *t = n > 1 ? v[1] : "basic"; int m = n > 2 ? atoi(v[2]) : 0, k, pid[16]; u32 sd = n > 3 ? atoi(v[3]) : 1; seed = 12344 + sd * 7919;
	fd = open("/dev/dri/renderD128", O_RDWR); if (fd < 0) { printf("no device: %d\n", errno); return 1; } OK(!mk(&code, 4096, TINYGPU_BO_PROGRAM)); { struct drm_tinygpu_info i = { 0 }; OK(!call(fd, DRM_IOCTL_TINYGPU_INFO, &i)); mem = i.memory; }
	if (!strcmp(t, "basic")) basic(); else if (!strcmp(t, "bad")) bad(m ? m : 1); else if (!strcmp(t, "evict")) evict(12, mem / 200 * 39, m ? m : 300, 4); else if (!strcmp(t, "screen")) screen(); else if (!strcmp(t, "hang")) hang();
	else if (!strcmp(t, "stress") || !strcmp(t, "kill")) { int kl = t[0] == 'k', np = kl ? 6 : 5; for (k = 0; k < np; k++) if (!(pid[k] = fork())) { fd = open("/dev/dri/renderD128", O_RDWR); seed = 77 + 1000 * k + 104729 * sd; OK(!mk(&code, 4096, TINYGPU_BO_PROGRAM)); do evict(4, mem / 8, m ? m : 100, 5); while (kl && !nbad); exit(nbad != 0); }
		for (k = 0; k < np; k++) { if (kl) { nap_us(300000); kill(pid[k], 9); } int r = child(pid[k]); if (r != (kl ? 1009 : 0)) { nbad++; printf("child %d: %d\n", k, r); } } if (kl) basic(); }
	if (!strcmp(t, "memory")) { printf("memory: %u KB\n", mem >> 10); OK(mem >> 10 == (u32)m); }
	printf("RESULT %s: %s, the fake saw %u launches, %u passes, %u bad things, addresses up to %u KB\n", t, nbad ? "WRONG" : "right", num("/sys/kernel/debug/tinygpu_fake/launches"), num("/sys/kernel/debug/tinygpu_fake/passes"), num("/sys/kernel/debug/tinygpu_fake/bad"), num("/sys/kernel/debug/tinygpu_fake/top") >> 10);
	return nbad != 0;
}
