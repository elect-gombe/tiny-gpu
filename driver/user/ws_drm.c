// SPDX-License-Identifier: MIT
/* tg_winsys on the kernel driver (driver/kernel/tinygpu_drv.c) */
#include <errno.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include "tg_draw.h"

struct ws { struct tg_winsys w; int fd; uint64_t last; };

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

static int submit(struct tg_winsys *w, const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *rel, u32 nrel, const u32 *h, u32 nbo)
{
	struct ws *s = (struct ws *)w; int r;
	struct drm_tinygpu_submit a = { .cmds = (uintptr_t)cmds, .relocs = (uintptr_t)rel, .bos = (uintptr_t)h, .cmd_words = words, .reloc_count = nrel, .bo_count = nbo };

	__sync_synchronize();
	r = call(s->fd, DRM_IOCTL_TINYGPU_SUBMIT, &a);
	if (!r)
		s->last = a.seqno;
	return r;
}

static int finish(struct tg_winsys *w)
{
	struct ws *s = (struct ws *)w; struct drm_tinygpu_wait a = { .seqno = s->last, .timeout_ns = 10000000000ll };

	int r;

	do							/* (every job ends: the kernel driver gives up one that hangs) */
		r = s->last ? call(s->fd, DRM_IOCTL_TINYGPU_WAIT, &a) : 0;
	while (r == -ETIME);
	return r;
}

struct tg_winsys *tg_winsys_drm(int fd)
{
	struct ws *s = calloc(1, sizeof *s);

	if (s)
		{ struct drm_tinygpu_info n = { 0 }; int r = call(fd, DRM_IOCTL_TINYGPU_INFO, &n); s->w = (struct tg_winsys){ create, destroy, submit, finish, r ? 640 : n.width, r ? 480 : n.height }; s->fd = fd; }
	return s ? &s->w : 0;
}
