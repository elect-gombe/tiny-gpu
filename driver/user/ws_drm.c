// SPDX-License-Identifier: MIT
/* tg_winsys on the kernel driver (driver/kernel/tinygpu_drv.c) */
#include <errno.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include "tg_draw.h"

struct ws { struct tg_winsys w; int fd; uint64_t last, seq[8]; };

static int call(int fd, unsigned long nr, void *a)
{
	int r;

	do
		r = ioctl(fd, nr, a);
	while (r < 0 && (errno == EINTR || errno == EAGAIN));
	return r < 0 ? -errno : 0;
}

static void destroy(struct tg_winsys *w, struct tg_bo *b)
{
	struct drm_gem_close c = { .handle = b->handle };

	if (b->map)
		munmap(b->map, b->size);
	call(((struct ws *)w)->fd, DRM_IOCTL_GEM_CLOSE, &c);
}

static int create(struct tg_winsys *w, u32 size, u32 flags, struct tg_bo *b)
{
	int fd = ((struct ws *)w)->fd, r; struct drm_tinygpu_gem_create c = { .size = size, .flags = flags }; struct drm_tinygpu_gem_mmap m = { 0 };

	r = call(fd, DRM_IOCTL_TINYGPU_GEM_CREATE, &c);
	if (r)
		return r;
	*b = (struct tg_bo){ c.handle, c.size, 0 }; m.handle = c.handle;
	r = call(fd, DRM_IOCTL_TINYGPU_GEM_MMAP, &m);
	if (!r) {
		b->map = mmap(0, c.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, m.offset);
		if (b->map == MAP_FAILED)
			r = -errno, b->map = 0;
	}
	if (r)
		destroy(w, b);
	return r;
}

static int import(struct tg_winsys *w, int dma, struct tg_bo *b)
{
	struct drm_prime_handle p = { .fd = dma }; long size = lseek(dma, 0, SEEK_END); int r = size < 0 ? -errno : call(((struct ws *)w)->fd, DRM_IOCTL_PRIME_FD_TO_HANDLE, &p);

	if (!r)
		*b = (struct tg_bo){ p.handle, size, 0 };
	return r;
}

static int submit(struct tg_winsys *w, const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *rel, u32 nrel, const u32 *h, u32 nbo)
{
	struct ws *s = (struct ws *)w; int r;
	struct drm_tinygpu_submit a = { .cmds = (uintptr_t)cmds, .relocs = (uintptr_t)rel, .bos = (uintptr_t)h, .cmd_words = words, .reloc_count = nrel, .bo_count = nbo };

	__sync_synchronize();
	r = call(s->fd, DRM_IOCTL_TINYGPU_SUBMIT, &a);
	if (!r)
		s->last = s->seq[++w->sent % 8] = a.seqno;
	return r;
}

static int wait_seq(struct ws *s, uint64_t seq)
{
	struct drm_tinygpu_wait a = { .seqno = seq, .timeout_ns = 10000000000ll };

	int r;

	do							/* (every job ends: the kernel driver gives up one that hangs) */
		r = seq ? call(s->fd, DRM_IOCTL_TINYGPU_WAIT, &a) : 0;
	while (r == -ETIME);
	return r;
}

static int finish(struct tg_winsys *w) { return wait_seq((struct ws *)w, ((struct ws *)w)->last); }
static int finish_to(struct tg_winsys *w, unsigned long long n)
{
	n = n > w->sent ? w->sent : n + 8 <= w->sent ? w->sent - 7 : n;		/* (longer ago than the numbers that are kept: the oldest of them) */
	return wait_seq((struct ws *)w, ((struct ws *)w)->seq[n % 8]);
}

struct tg_winsys *tg_winsys_drm(int fd)
{
	struct ws *s = calloc(1, sizeof *s);

	if (s)
		{ struct drm_tinygpu_info n = { 0 }; int r = call(fd, DRM_IOCTL_TINYGPU_INFO, &n); s->w = (struct tg_winsys){ create, destroy, submit, finish, import, r ? 640 : n.width, r ? 480 : n.height, finish_to }; s->fd = fd;
			const char *m = getenv("TINYGPU_MORE"); s->w.more = m ? (u32)atoi(m) & (TG_MORE_FIELDS | TG_MORE_PIXELS | TG_MORE_LD2 | TG_MORE_ST2 | TG_MORE_LONG | TG_MORE_FUNCTIONS | TG_MORE_GROUPS) : r ? 0 : (n.features & TINYGPU_INFO_FIELDS ? TG_MORE_FIELDS : 0) | (n.features & TINYGPU_INFO_PIXELS ? TG_MORE_PIXELS : 0) |
				(n.features & TINYGPU_INFO_LD2 ? TG_MORE_LD2 : 0) | (n.features & TINYGPU_INFO_ST2 ? TG_MORE_ST2 : 0) | (n.features & TINYGPU_INFO_LONG ? TG_MORE_LONG : 0) | (n.features & TINYGPU_INFO_FUNCTIONS ? TG_MORE_FUNCTIONS : 0) | (n.features & TINYGPU_INFO_GROUPS ? TG_MORE_GROUPS : 0);
			if (!r)						/* (TINYGPU_MORE is about the instructions) */
				s->w.more |= (n.features & TINYGPU_INFO_COPY ? TG_MORE_COPY : 0) | (n.features & TINYGPU_INFO_MERGE ? TG_MORE_MERGE : 0) | (n.features & TINYGPU_INFO_HALF ? TG_MORE_HALF : 0) | (n.features & TINYGPU_INFO_NEIGHBOURS ? TG_MORE_NEIGHBOURS : 0); }
	return s ? &s->w : 0;
}
