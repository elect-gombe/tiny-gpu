/* SPDX-License-Identifier: MIT OR GPL-2.0 */
/* The pointer (part of tinygpu_drv.c). The circuit shows one frame and nothing over it, so the driver itself puts the small picture into the frame that is shown, in the blanking, and keeps what was under it.
 * Without this the desktop draws the whole screen again whenever the mouse moves.
 *  - A new frame gets the pointer before it is shown; the old one is made clean again at the blanking in which it goes, before anybody is told that it is free.
 *  - A pointer that moved is moved at the next blanking. */

struct tg_put {					/* a frame with the pointer in it */
	struct drm_gem_object *obj; void __iomem *at;
	int x, y, w, h; u32 number;		/* (w = 0: nothing is in it) */
	u16 under[TG_CURSOR * TG_CURSOR];
};
struct tg_cursor {
	struct drm_plane plane;
	spinlock_t lock;			/* all below; the interrupt takes it */
	struct tg_put put[2], *shown, *next;	/* next->obj: goes on the screen at the next blanking */
	int x, y, w, h, left, top; u32 number;	/* where it should be (from the first pixel that is seen, which is at left, top of its picture); another number after each change */
	u32 image[TG_CURSOR * TG_CURSOR], load[TG_CURSOR * TG_CURSOR];
};

static u32 tg_over(u32 dst, u32 max, u32 src, u32 a) { u32 v = src + (dst * 255 + max / 2) / max * (255 - a) / 255; return (min(v, 255u) * max + 127) / 255; }

static void tg_take_out(struct tg_put *p)
{
	for (int y = 0; p->obj && y < p->h; y++)
		memcpy_toio(p->at + TG_STRIDE * (p->y + y) + 2 * p->x, p->under + TG_CURSOR * y, 2 * p->w);
	p->w = p->h = 0;
}

static void tg_put_in(struct tg_cursor *c, struct tg_put *p)
{
	int x0 = max(c->x, 0), y0 = max(c->y, 0), x1 = min(c->x + c->w, (int)TG_WIDTH), y1 = min(c->y + c->h, (int)TG_HEIGHT); u16 row[TG_CURSOR];

	p->number = c->number; p->w = p->h = 0;
	if (x1 <= x0 || y1 <= y0)
		return;
	p->x = x0; p->y = y0; p->w = x1 - x0; p->h = y1 - y0;
	mb();					/* (what the GPU drew) */
	for (int y = 0; y < p->h; y++) {
		void __iomem *at = p->at + TG_STRIDE * (y0 + y) + 2 * x0; const u32 *s = c->image + TG_CURSOR * (y0 - c->y + y) + (x0 - c->x); u16 *u = p->under + TG_CURSOR * y;

		memcpy_fromio(u, at, 2 * p->w);
		for (int x = 0; x < p->w; x++) {
			u32 v = s[x], a = v >> 24, d = u[x];

			row[x] = tg_over(d >> 11, 31, v >> 16 & 255, a) << 11 | tg_over(d >> 5 & 63, 63, v >> 8 & 255, a) << 5 | tg_over(d & 31, 31, v & 255, a);
		}
		memcpy_toio(at, row, 2 * p->w);
	}
}

static void tg_cursor_blank(struct tg_device *tg)	/* in the interrupt, before the frame's end is told */
{
	struct tg_cursor *c = tg->cursor; unsigned long flags; bool drawn = false;

	spin_lock_irqsave(&c->lock, flags);
	if (c->next->obj) {
		tg_take_out(c->shown); c->shown->obj = NULL;
		swap(c->shown, c->next); drawn = true;
	}
	if (c->shown->obj && c->shown->number != c->number) {
		tg_take_out(c->shown); tg_put_in(c, c->shown); drawn = true;
	}
	if (drawn)
		mb();				/* (to the memory, where the screen reads; on the AE350 this empties the data cache: not at every frame) */
	spin_unlock_irqrestore(&c->lock, flags);
}

static void tg_cursor_frame(struct tg_device *tg, struct drm_gem_object *obj, void __iomem *at)	/* this one is shown from the next blanking on */
{
	struct tg_cursor *c = tg->cursor; unsigned long flags; bool pending;

	spin_lock_irqsave(&c->lock, flags);
	pending = c->next->obj;
	if ((pending ? c->next->obj : c->shown->obj) != obj) {
		if (pending)
			tg_take_out(c->next);
		c->next->obj = NULL;
		if (c->shown->obj != obj) {
			c->next->obj = obj; c->next->at = at;
			tg_put_in(c, c->next);
		}
	}
	mb();					/* (also what a program drew with the CPU) */
	spin_unlock_irqrestore(&c->lock, flags);
}

static void tg_cursor_forget(struct tg_device *tg, struct drm_gem_object *obj)	/* NULL: whatever it is */
{
	struct tg_cursor *c = tg->cursor; unsigned long flags;

	spin_lock_irqsave(&c->lock, flags);
	for (int k = 0; k < 2; k++)
		if (c->put[k].obj && (!obj || c->put[k].obj == obj)) {
			tg_take_out(c->put + k); c->put[k].obj = NULL;
		}
	mb();
	spin_unlock_irqrestore(&c->lock, flags);
}

static int tg_cursor_check(struct drm_plane *plane, struct drm_atomic_state *state)
{
	struct drm_plane_state *n = drm_atomic_get_new_plane_state(state, plane);

	if (!n->fb || !n->crtc)
		return 0;
	if (n->fb->width > TG_CURSOR || n->fb->height > TG_CURSOR || n->src_x || n->src_y || n->src_w >> 16 != n->fb->width || n->src_h >> 16 != n->fb->height)
		return -EINVAL;
	return drm_atomic_helper_check_plane_state(n, drm_atomic_get_new_crtc_state(state, n->crtc), DRM_PLANE_NO_SCALING, DRM_PLANE_NO_SCALING, true, true);
}

static void tg_cursor_update(struct drm_plane *plane, struct drm_atomic_state *state)
{
	struct tg_cursor *c = container_of(plane, struct tg_cursor, plane); struct drm_plane_state *n = plane->state, *o = drm_atomic_get_old_plane_state(state, plane);
	const struct iosys_map *map = to_drm_shadow_plane_state(n)->data; unsigned long flags; int w = n->fb->width, h = n->fb->height, x0 = w, y0 = h, x1 = 0, y1 = 0; bool same = o->fb == n->fb && c->number;

	if (!same) {				/* its picture, and the part of it that is not empty (the frame may be 64 wide and an arrow is not) */
		for (int y = 0; y < h; y++) {
			iosys_map_memcpy_from(c->load + TG_CURSOR * y, map, n->fb->pitches[0] * y, 4 * w);
			for (int x = 0; x < w; x++)
				if (c->load[TG_CURSOR * y + x]) {
					x0 = min(x0, x); x1 = max(x1, x + 1); y0 = min(y0, y); y1 = max(y1, y + 1);
				}
		}
	}
	spin_lock_irqsave(&c->lock, flags);
	if (!same) {
		c->w = max(x1 - x0, 0); c->h = max(y1 - y0, 0); c->left = x0; c->top = y0;
		for (int y = 0; y < c->h; y++)
			memcpy(c->image + TG_CURSOR * y, c->load + TG_CURSOR * (y0 + y) + x0, 4 * c->w);
	}
	if (!same || c->x != n->crtc_x + c->left || c->y != n->crtc_y + c->top) {
		c->x = n->crtc_x + c->left; c->y = n->crtc_y + c->top; c->number++;
	}
	spin_unlock_irqrestore(&c->lock, flags);
}

static void tg_cursor_disable(struct drm_plane *plane, struct drm_atomic_state *state)
{
	struct tg_cursor *c = container_of(plane, struct tg_cursor, plane); unsigned long flags;

	spin_lock_irqsave(&c->lock, flags);
	c->w = c->h = 0; c->number++;
	spin_unlock_irqrestore(&c->lock, flags);
}

static const struct drm_plane_helper_funcs tg_cursor_helper = {
	DRM_GEM_SHADOW_PLANE_HELPER_FUNCS, .atomic_check = tg_cursor_check, .atomic_update = tg_cursor_update, .atomic_disable = tg_cursor_disable,
};
static const struct drm_plane_funcs tg_cursor_funcs = {
	DRM_GEM_SHADOW_PLANE_FUNCS, .update_plane = drm_atomic_helper_update_plane, .disable_plane = drm_atomic_helper_disable_plane, .destroy = drm_plane_cleanup,
};

static int tg_cursor_init(struct tg_device *tg)
{
	static const u32 formats[] = { DRM_FORMAT_ARGB8888 }; static const u64 modifiers[] = { DRM_FORMAT_MOD_LINEAR, DRM_FORMAT_MOD_INVALID };
	struct tg_cursor *c = tg->cursor; int ret = drm_universal_plane_init(&tg->drm, &c->plane, drm_crtc_mask(&tg->pipe.crtc), &tg_cursor_funcs, formats, ARRAY_SIZE(formats), modifiers, DRM_PLANE_TYPE_CURSOR, NULL);

	if (ret)
		return ret;
	drm_plane_helper_add(&c->plane, &tg_cursor_helper);
	tg->pipe.crtc.cursor = &c->plane; tg->drm.mode_config.cursor_width = tg->drm.mode_config.cursor_height = TG_CURSOR;
	return 0;
}
