/* SPDX-License-Identifier: MIT */
/* What a desktop is made of: upright rectangles, each one colour or a piece of a picture, some see-through. No OpenGL and no vertices: every rectangle is a polygon with 12 numbers, one program
 * draws all kinds, and all that do not lie see-through on one another go into the same pass (one job, nothing to wait for).
 * Big ones of one colour, or in RGB565 texel on pixel, are done by the DMA if there is one (TG_MORE_COPY): no threads for them. driver/wlroots/ sits on it. */
#ifndef TG_2D_H
#define TG_2D_H
#include "tg_draw.h"

struct tg_2d_src {				/* a picture: 32 bits a pixel, blue in the lowest byte (alpha: multiplied in already), or RGB565 */
	const struct tg_bo *bo; u32 at, pitch;	/* bytes; pitch: a multiple of a pixel */
	int rgb565, no_alpha, rgba;		/* rgba: red in the lowest byte */
};
struct tg_2d_rect {
	int x0, y0, x1, y1;			/* in the frame, from the upper left corner */
	int blend; u32 alpha;			/* over what is there; 0 .. 255 on top of the picture's own alpha (255: as it is) */
	u32 colour;				/* without a picture: like one of its pixels */
	const struct tg_2d_src *src;		/* the texel for the frame's pixel x, y: u = (u0 + x * ux + y * uy) >> 16, v alike (the nearest one; the numbers may run over 32 bits) */
	u32 u0, ux, uy, v0, vx, vy;
};
struct tg_2d;
struct tg_2d *tg_2d_create(struct tg_winsys *);
void tg_2d_destroy(struct tg_2d *);
void tg_2d_drop(struct tg_2d *);			/* forgets the rectangles since the last flush */
int tg_2d_add(struct tg_2d *, const struct tg_2d_rect *);	/* (src is copied) */
/* into an RGB565 frame with rows of 2048 bytes that has room for whole tiles of 64 x 32; everything beside the rectangles stays. One submit(); it waits only for records that are still in use */
int tg_2d_flush(struct tg_2d *, const struct tg_bo *frame, int w, int h);
struct tg_2d_stats { u32 rects, passes, tiles, kept, copies, copied; };	/* copies: rectangles that the DMA did (TINYGPU_COPY=0: none), copied: their pixels */
const struct tg_2d_stats *tg_2d_stats(const struct tg_2d *);
#endif
