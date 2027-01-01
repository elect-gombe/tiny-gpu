/* SPDX-License-Identifier: MIT */
/* A renderer of wlroots that hands its rectangles to tiny-gpu directly (../user/tg_2d.c): one job a picture, without OpenGL. The screen is RGB565. What the GPU can not draw into (the pointer's
 * little picture, 32 bits a pixel) is painted here by the CPU. What is scaled takes the nearest texel. install.sh puts it into wlroots; WLR_RENDERER=gles2 takes Mesa as before. */
#include <drm_fourcc.h>
#include <fcntl.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wlr/render/drm_format_set.h>
#include <wlr/render/interface.h>
#include <wlr/util/log.h>
#include <wlr/util/transform.h>
#include <xf86drm.h>
#include "render/tinygpu.h"
#include "user/tg_2d.h"

struct tg_import { struct wl_list link; struct tg_renderer *r; struct wlr_buffer *buffer; struct wl_listener destroy; struct tg_bo bo; struct wlr_dmabuf_attributes a; };
struct tg_renderer {
	struct wlr_renderer base; int fd; struct tg_winsys *ws; struct tg_2d *g; struct wlr_drm_format_set in, out; struct wl_list imports, textures;
	uint64_t done;			/* jobs, as ws->sent */
};
struct tg_wtexture { struct wlr_texture base; struct tg_renderer *r; struct wl_list link; struct tg_bo bo; struct tg_2d_src src; uint32_t format; uint64_t used; struct wlr_buffer *buffer; };	/* buffer: a client's GPU buffer (or ours), used as it is; else bo is a copy */
struct tg_wpass { struct wlr_render_pass base; struct tg_renderer *r; struct wlr_buffer *buffer; struct tg_import *frame; uint32_t *cpu; size_t stride; bool bad; };

static struct tg_renderer *rend(struct wlr_renderer *r) { struct tg_renderer *p = wl_container_of(r, p, base); return p; }
static struct tg_wtexture *tex(struct wlr_texture *t) { struct tg_wtexture *p = wl_container_of(t, p, base); return p; }

static void wait_for(struct tg_renderer *r, uint64_t job)
{
	if (job > r->done) {						/* (the pictures begun since then go on) */
		r->ws->finish_to(r->ws, job); r->done = job < r->ws->sent ? job : r->ws->sent;
	}
}

/* ---- buffers of others: one handle a buffer, however often it comes */
static void import_gone(struct tg_import *i)
{
	struct tg_import *o; bool other = false;

	wl_list_remove(&i->link); wl_list_remove(&i->destroy.link);
	wl_list_for_each(o, &i->r->imports, link)
		other |= o->bo.handle == i->bo.handle;
	if (!other)
		i->r->ws->destroy(i->r->ws, &i->bo);
	free(i);
}
static void handle_gone(struct wl_listener *l, void *data) { struct tg_import *i = wl_container_of(l, i, destroy); import_gone(i); }
static struct tg_import *import(struct tg_renderer *r, struct wlr_buffer *b)
{
	struct tg_import *i; struct wlr_dmabuf_attributes a;

	wl_list_for_each(i, &r->imports, link)
		if (i->buffer == b)
			return i;
	if (!wlr_buffer_get_dmabuf(b, &a) || a.n_planes != 1 || !(i = calloc(1, sizeof(*i))))
		return NULL;
	if (r->ws->import(r->ws, a.fd[0], &i->bo)) {
		free(i); return NULL;
	}
	i->r = r; i->buffer = b; i->a = a; i->destroy.notify = handle_gone; wl_signal_add(&b->events.destroy, &i->destroy); wl_list_insert(&r->imports, &i->link); return i;
}

/* ---- textures */
static bool copy(struct tg_wtexture *t, struct wlr_buffer *b, const pixman_region32_t *damage)
{
	void *data; uint32_t format; size_t stride; int n; pixman_region32_t all; const uint32_t bpp = t->src.rgb565 ? 2 : 4;

	if (!wlr_buffer_begin_data_ptr_access(b, WLR_BUFFER_DATA_PTR_ACCESS_READ, &data, &format, &stride))
		return false;
	if (format != t->format || (uint32_t)b->width != t->base.width || (uint32_t)b->height != t->base.height) {
		wlr_buffer_end_data_ptr_access(b); return false;
	}
	wait_for(t->r, t->used);
	pixman_region32_init_rect(&all, 0, 0, b->width, b->height);
	if (damage)
		pixman_region32_intersect(&all, &all, damage);
	const pixman_box32_t *q = pixman_region32_rectangles(&all, &n);
	for (int k = 0; k < n; k++)
		for (int y = q[k].y1; y < q[k].y2; y++)
			memcpy((char *)t->bo.map + y * t->src.pitch + bpp * q[k].x1, (const char *)data + y * stride + bpp * q[k].x1, bpp * (q[k].x2 - q[k].x1));
	pixman_region32_fini(&all); wlr_buffer_end_data_ptr_access(b); return true;
}
static bool texture_update(struct wlr_texture *base, struct wlr_buffer *b, const pixman_region32_t *damage) { return !tex(base)->buffer && copy(tex(base), b, damage); }
static bool texture_read(struct wlr_texture *base, const struct wlr_texture_read_pixels_options *o)
{
	struct tg_wtexture *t = tex(base); struct wlr_box s; const uint32_t bpp = t->src.rgb565 ? 2 : 4; const char *from = t->bo.map; size_t stride = t->src.pitch; void *data; uint32_t format;

	if (o->format != t->format && (bpp != 4 || (o->format != DRM_FORMAT_XRGB8888 && o->format != DRM_FORMAT_ARGB8888))) {
		wlr_log(WLR_ERROR, "Cannot read pixels in another format"); return false;
	}
	if (t->buffer) {
		if (!wlr_buffer_begin_data_ptr_access(t->buffer, WLR_BUFFER_DATA_PTR_ACCESS_READ, &data, &format, &stride))
			return false;
		from = data;
	}
	wait_for(t->r, t->r->ws->sent); wlr_texture_read_pixels_options_get_src_box(o, base, &s); char *to = wlr_texture_read_pixel_options_get_data(o);
	for (int y = 0; y < s.height; y++)
		memcpy(to + y * o->stride, from + (s.y + y) * stride + bpp * s.x, bpp * s.width);
	if (t->src.no_alpha && o->format == DRM_FORMAT_ARGB8888)
		for (int y = 0; y < s.height; y++)
			for (int x = 0; x < s.width; x++)
				((uint32_t *)(to + y * o->stride))[x] |= 0xFF000000;
	if (t->buffer)
		wlr_buffer_end_data_ptr_access(t->buffer);
	return true;
}
static uint32_t texture_read_format(struct wlr_texture *base) { return tex(base)->format; }
static void texture_destroy(struct wlr_texture *base)
{
	struct tg_wtexture *t = tex(base);

	wl_list_remove(&t->link);
	if (t->buffer)
		wlr_buffer_unlock(t->buffer);
	else if (t->bo.handle)
		t->r->ws->destroy(t->r->ws, &t->bo);			/* (a job that uses it keeps it) */
	free(t);
}
static const struct wlr_texture_impl texture_impl = { .update_from_buffer = texture_update, .read_pixels = texture_read, .preferred_read_format = texture_read_format, .destroy = texture_destroy };

static bool known(uint32_t f) { return f == DRM_FORMAT_ARGB8888 || f == DRM_FORMAT_XRGB8888 || f == DRM_FORMAT_RGB565; }
static struct wlr_texture *texture_from_buffer(struct wlr_renderer *base, struct wlr_buffer *b)
{
	struct tg_renderer *r = rend(base); struct tg_wtexture *t = calloc(1, sizeof(*t)); struct tg_import *i; void *data; size_t stride; struct wlr_dmabuf_attributes a;

	if (!t)
		return NULL;
	wlr_texture_init(&t->base, base, &texture_impl, b->width, b->height); t->r = r; wl_list_insert(&r->textures, &t->link);
	if (wlr_buffer_get_dmabuf(b, &a)) {
		if (!known(a.format) || !(i = import(r, b)) || (i->a.offset[0] | i->a.stride[0]) % (a.format == DRM_FORMAT_RGB565 ? 2 : 4) || i->a.offset[0] & 3 || (uint64_t)i->a.offset[0] + (uint64_t)i->a.stride[0] * b->height > i->bo.size)
			goto bad;
		t->format = a.format; t->buffer = wlr_buffer_lock(b); t->src = (struct tg_2d_src){ .at = i->a.offset[0], .pitch = i->a.stride[0] };
	} else {
		if (!wlr_buffer_begin_data_ptr_access(b, WLR_BUFFER_DATA_PTR_ACCESS_READ, &data, &t->format, &stride))
			goto bad;
		wlr_buffer_end_data_ptr_access(b);
		if (!known(t->format))
			goto bad;
		t->src.pitch = ((t->format == DRM_FORMAT_RGB565 ? 2 : 4) * b->width + 3) & ~3u;
	}
	t->src.rgb565 = t->format == DRM_FORMAT_RGB565; t->src.no_alpha = t->format != DRM_FORMAT_ARGB8888;
	if (!t->buffer && (r->ws->create(r->ws, t->src.pitch * b->height, 0, &t->bo) || !copy(t, b, NULL)))
		goto bad;
	return &t->base;
bad:
	wlr_log(WLR_ERROR, "tiny-gpu: no texture from this buffer (%d x %d)", b->width, b->height); texture_destroy(&t->base); return NULL;
}

/* ---- a picture */
static uint32_t over255(uint32_t x) { return (x + 127) / 255; }
static void cpu_rect(struct tg_wpass *p, const struct tg_2d_rect *r, const char *map)
{
	for (int y = r->y0; y < r->y1; y++)
		for (int x = r->x0; x < r->x1; x++) {
			uint32_t c = r->colour, *d = (uint32_t *)((char *)p->cpu + y * p->stride) + x, o = 0;

			if (r->src) {
				uint32_t u = (r->u0 + x * r->ux + y * r->uy) >> 16, v = (r->v0 + x * r->vx + y * r->vy) >> 16; const char *q = map + v * r->src->pitch;

				if (r->src->rgb565) {
					c = ((const uint16_t *)q)[u]; c = ((c & 31) * 527 + 23) >> 6 | (((c >> 5 & 63) * 259 + 33) >> 6) << 8 | (((c >> 11) * 527 + 23) >> 6) << 16;
				} else {
					c = ((const uint32_t *)q)[u];
				}
				c |= r->src->no_alpha ? 0xFF000000 : 0;
			}
			if (r->blend)
				for (int k = 0; k < 32; k += 8) {
					uint32_t a = over255((c >> 24) * r->alpha), v = over255((c >> k & 255) * r->alpha) + over255((*d >> k & 255) * (255 - a)); o |= (v < 255 ? v : 255) << k;
				}
			*d = r->blend ? o : c;
		}
}
static void add(struct tg_wpass *p, struct tg_2d_rect *r, const struct wlr_box *box, const pixman_region32_t *clip, struct tg_wtexture *t)
{
	pixman_region32_t g; int n; const char *map = NULL; void *data = NULL; uint32_t format; size_t stride;

	pixman_region32_init_rect(&g, box->x, box->y, box->width, box->height); pixman_region32_intersect_rect(&g, &g, 0, 0, p->buffer->width, p->buffer->height);
	if (clip)
		pixman_region32_intersect(&g, &g, clip);
	const pixman_box32_t *q = pixman_region32_rectangles(&g, &n);
	if (n && p->cpu && t) {
		if (!t->buffer)
			map = t->bo.map;
		else if (wlr_buffer_begin_data_ptr_access(t->buffer, WLR_BUFFER_DATA_PTR_ACCESS_READ, &data, &format, &stride))
			wait_for(p->r, p->r->ws->sent), map = data;
		else
			n = 0, p->bad = true;
	}
	for (int k = 0; k < n; k++) {
		r->x0 = q[k].x1; r->y0 = q[k].y1; r->x1 = q[k].x2; r->y1 = q[k].y2;
		if (p->cpu)
			cpu_rect(p, r, map);
		else if (tg_2d_add(p->r->g, r))
			p->bad = true;
	}
	if (data)
		wlr_buffer_end_data_ptr_access(t->buffer);
	if (n && t && !p->cpu)
		t->used = p->r->ws->sent + 1;
	pixman_region32_fini(&g);
}
static uint32_t byte(float v) { return v <= 0 ? 0 : v >= 1 ? 255 : (uint32_t)(v * 255 + .5f); }
static void add_rect(struct wlr_render_pass *base, const struct wlr_render_rect_options *o)
{
	struct tg_wpass *p = wl_container_of(base, p, base); struct wlr_box box; const struct wlr_render_color *c = &o->color; struct tg_2d_rect r = { .alpha = 255, .blend = c->a != 1 && o->blend_mode != WLR_RENDER_BLEND_MODE_NONE };

	wlr_render_rect_options_get_box(o, p->buffer, &box); r.colour = byte(c->a) << 24 | byte(c->r) << 16 | byte(c->g) << 8 | byte(c->b); add(p, &r, &box, o->clip, NULL);
}
static void add_texture(struct wlr_render_pass *base, const struct wlr_render_texture_options *o)
{
	static const int turn[8][4] = { { 1, 0, 0, 1 }, { 0, 1, -1, 0 }, { -1, 0, 0, -1 }, { 0, -1, 1, 0 }, { -1, 0, 0, 1 }, { 0, 1, 1, 0 }, { 1, 0, 0, -1 }, { 0, -1, -1, 0 } };	/* (wlr_matrix.c) */
	struct tg_wpass *p = wl_container_of(base, p, base); struct tg_wtexture *t = tex(o->texture); struct wlr_box d; struct wlr_fbox s; struct tg_2d_src src = t->src; struct tg_import *i;
	const int *m = turn[o->transform & WL_OUTPUT_TRANSFORM_90 ? wlr_output_transform_invert(o->transform) : o->transform]; struct tg_2d_rect r = { .alpha = byte(wlr_render_texture_options_get_alpha(o)), .src = &src };

	wlr_render_texture_options_get_src_box(o, &s); wlr_render_texture_options_get_dst_box(o, &d);
	if (d.width <= 0 || d.height <= 0)
		return;
	src.bo = &t->bo;
	if (t->buffer) {
		if (!(i = import(p->r, t->buffer))) {
			p->bad = true; return;
		}
		src.bo = &i->bo;
	}
	r.blend = r.alpha != 255 || (o->blend_mode != WLR_RENDER_BLEND_MODE_NONE && !src.no_alpha);
	/* the texel of the middle of the pixel 0, 0; steps cut towards 0, so that the last one is still inside */
	double ux = trunc(65536 * s.width * m[0] / d.width), uy = trunc(65536 * s.width * m[1] / d.height), vx = trunc(65536 * s.height * m[2] / d.width), vy = trunc(65536 * s.height * m[3] / d.height), a = .5 / d.width - .5, b = .5 / d.height - .5;
	r.u0 = (int64_t)floor(65536 * (s.x + s.width * (.5 + m[0] * a + m[1] * b)) - d.x * ux - d.y * uy); r.v0 = (int64_t)floor(65536 * (s.y + s.height * (.5 + m[2] * a + m[3] * b)) - d.x * vx - d.y * vy);
	r.ux = (int64_t)ux; r.uy = (int64_t)uy; r.vx = (int64_t)vx; r.vy = (int64_t)vy; add(p, &r, &d, o->clip, t);
}
static bool submit(struct wlr_render_pass *base)
{
	struct tg_wpass *p = wl_container_of(base, p, base); bool ok = !p->bad;

	if (p->cpu) {
		wlr_buffer_end_data_ptr_access(p->buffer);
	} else {
		int e = tg_2d_flush(p->r->g, &p->frame->bo, p->buffer->width, p->buffer->height);

		if (e)
			wlr_log(WLR_ERROR, "tiny-gpu refuses a picture: %s", strerror(-e)), ok = false;
	}
	wlr_buffer_unlock(p->buffer); free(p); return ok;
}
static const struct wlr_render_pass_impl pass_impl = { .submit = submit, .add_texture = add_texture, .add_rect = add_rect };

static struct wlr_render_pass *begin(struct wlr_renderer *base, struct wlr_buffer *b, const struct wlr_buffer_pass_options *o)
{
	struct tg_renderer *r = rend(base); struct tg_wpass *p = calloc(1, sizeof(*p)); struct tg_import *i; void *data; uint32_t format;

	if (!p)
		return NULL;
	wlr_render_pass_init(&p->base, &pass_impl); p->r = r; i = import(r, b);
	if (i && i->a.format == DRM_FORMAT_RGB565 && i->a.stride[0] == 2048 && !i->a.offset[0] && (unsigned)b->width <= r->ws->max_w && (unsigned)b->height <= r->ws->max_h && i->bo.size >= 2048u * ((b->height + 31) & ~31)) {
		p->frame = i;
	} else if (!wlr_buffer_begin_data_ptr_access(b, WLR_BUFFER_DATA_PTR_ACCESS_READ | WLR_BUFFER_DATA_PTR_ACCESS_WRITE, &data, &format, &p->stride)) {
		free(p); return NULL;
	} else if (format != DRM_FORMAT_ARGB8888 && format != DRM_FORMAT_XRGB8888) {
		wlr_log(WLR_ERROR, "tiny-gpu: a picture of %d x %d that nobody can draw", b->width, b->height); wlr_buffer_end_data_ptr_access(b); free(p); return NULL;
	} else {
		p->cpu = data;
	}
	p->buffer = wlr_buffer_lock(b); return &p->base;
}

/* ---- */
static const struct wlr_drm_format_set *texture_formats(struct wlr_renderer *r, uint32_t caps) { return caps & (WLR_BUFFER_CAP_DATA_PTR | WLR_BUFFER_CAP_DMABUF) ? &rend(r)->in : NULL; }
static const struct wlr_drm_format_set *render_formats(struct wlr_renderer *r) { return &rend(r)->out; }
static int drm_fd(struct wlr_renderer *r) { return rend(r)->fd; }
static void destroy(struct wlr_renderer *base)
{
	struct tg_renderer *r = rend(base); struct tg_wtexture *t, *u; struct tg_import *i, *j;

	wl_list_for_each_safe(t, u, &r->textures, link)
		wlr_texture_destroy(&t->base);
	wl_list_for_each_safe(i, j, &r->imports, link)
		import_gone(i);
	tg_2d_destroy(r->g); free(r->ws); close(r->fd); wlr_drm_format_set_finish(&r->in); wlr_drm_format_set_finish(&r->out); free(r);
}
static const struct wlr_renderer_impl impl = { .get_texture_formats = texture_formats, .get_render_formats = render_formats, .destroy = destroy, .get_drm_fd = drm_fd, .texture_from_buffer = texture_from_buffer, .begin_buffer_pass = begin };

struct wlr_renderer *wlr_tinygpu_renderer_create_with_drm_fd(int fd)
{
	static const uint32_t f[3] = { DRM_FORMAT_ARGB8888, DRM_FORMAT_XRGB8888, DRM_FORMAT_RGB565 }; drmVersion *v = drmGetVersion(fd); bool ours = v && !strcmp(v->name, "tinygpu"); char *node = ours ? drmGetRenderDeviceNameFromFd(fd) : NULL; struct tg_renderer *r;

	drmFreeVersion(v);
	if (!node || !(r = calloc(1, sizeof(*r)))) {
		free(node); return NULL;
	}
	r->fd = open(node, O_RDWR | O_CLOEXEC); free(node);			/* (its own: handles of the screen's device are counted by somebody else) */
	if (r->fd < 0 || !(r->ws = tg_winsys_drm(r->fd)) || !(r->g = tg_2d_create(r->ws))) {
		if (r->fd >= 0)
			close(r->fd);
		free(r->ws); free(r); return NULL;
	}
	wl_list_init(&r->imports); wl_list_init(&r->textures);
	for (int k = 0; k < 3; k++) {
		wlr_drm_format_set_add(&r->in, f[k], DRM_FORMAT_MOD_INVALID); wlr_drm_format_set_add(&r->in, f[k], DRM_FORMAT_MOD_LINEAR);
		wlr_drm_format_set_add(&r->out, f[k], DRM_FORMAT_MOD_INVALID); wlr_drm_format_set_add(&r->out, f[k], DRM_FORMAT_MOD_LINEAR);
	}
	wlr_renderer_init(&r->base, &impl, WLR_BUFFER_CAP_DATA_PTR);		/* (only this: so the screen's buffers come from the kernel driver, not from Mesa) */
	wlr_log(WLR_INFO, "Creating tiny-gpu renderer"); return &r->base;
}
