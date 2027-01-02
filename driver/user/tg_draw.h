/* SPDX-License-Identifier: MIT */
/* The part of an OpenGL ES 2 driver below the API: draw calls -> jobs of tinygpu_drm.h. Its functions are cut like those of a Gallium driver (state objects, draw, flush), for Mesa to sit on
 * later; it needs only libc and the few functions of struct tg_winsys (the DRM device, or a simulator).
 *
 * How a frame is drawn (docs/driver-138k.md): draw calls are kept until tg_flush(). Then all vertices go through their shaders on the GPU, the CPU clips and makes the triangles' numbers,
 * and the pictures are drawn in as few passes as possible: a pass has one pixel program and one set of constants; every pass after the first goes on with the picture in memory. */
#ifndef TG_DRAW_H
#define TG_DRAW_H
#include <stdint.h>
#include <stddef.h>
#include "../uapi/tinygpu_drm.h"
typedef uint32_t u32;

struct tg_bo { u32 handle, size; void *map; };
#define TG_MORE_FIELDS	1u	/* FSAT, and floats to and from a field of a pixel. Never for a circuit without them: it takes FSAT for a branch and hangs */
#define TG_MORE_PIXELS	2u	/* SETF, LERP8, PK565, UP565 */
#define TG_MORE_COPY	4u	/* TINYGPU_CMD_COPY: COPY and FILL */
#define TG_MORE_MERGE	8u	/* .. MERGE and SWAP */
#define TG_MORE_HALF	16u	/* .. HALF and UPPER */
#define TG_MORE_LD2	32u	/* LD2: two words from the same 8 bytes of the memory, into registers 2 n and 2 n + 1. A circuit without it takes it for LD */
#define TG_MORE_ST2	64u	/* ST2 */
#define TG_MORE_LONG	256u	/* programs of up to 1024 instructions. Without it 512: older circuits read instruction 512 + n as n, and may never end */
#define TG_MORE_FUNCTIONS 512u	/* FRCP with bits 34:32 (1 / sqrt, sqrt, 2^x, log2, sin and cos of turns), and with bit 35. Without it they are all 1 / x */
#define TG_MORE_GROUPS	1024u	/* PASS_KEEP, PASS_MORE: passes one after the other in each tile. Without it each pass begins with no depths (tg_stats.lost_depth) */
#define TG_MORE_NEIGHBOURS 128u	/* PASS_NEIGHBOURS: the kernel's driver knows it (an older one refuses the job) */
struct tg_winsys {
	int (*create)(struct tg_winsys *, u32 size, u32 flags, struct tg_bo *);		/* mapped too */
	void (*destroy)(struct tg_winsys *, struct tg_bo *);
	int (*submit)(struct tg_winsys *, const u32 *cmds, u32 words, const struct drm_tinygpu_reloc *, u32 nrel, const u32 *handles, u32 nbo);
	int (*finish)(struct tg_winsys *);						/* waits for all that was submitted */
	int (*import)(struct tg_winsys *, int fd, struct tg_bo *);			/* a buffer of somebody else (a dma-buf), not mapped: map stays NULL. The same one twice has the same handle: destroy() it once. May be NULL */
	u32 max_w, max_h;								/* the biggest picture */
	int (*finish_to)(struct tg_winsys *, unsigned long long n);			/* waits for the first n of all submitted jobs; NULL: this winsys does not count */
	unsigned long long sent;							/* counted by submit() */
	u32 more;									/* TG_MORE_*: what not every circuit has */
};
struct tg_winsys *tg_winsys_drm(int fd);

struct tg_shader;									/* a file of tools/shc/tgsh.py */
struct tg_ctx;
struct tg_ctx *tg_create(struct tg_winsys *);
void tg_destroy(struct tg_ctx *);
struct tg_shader *tg_shader_load(struct tg_ctx *, const void *file, size_t bytes);		/* NULL: not such a file */
void tg_shader_free(struct tg_ctx *, struct tg_shader *);

/* A texture of RGBA8 (r in the lowest byte), with all its levels of detail if mip: made here by averaging 2 x 2; which one is used is chosen for each pair of triangles */
struct tg_texture { struct tg_bo bo; u32 w, h, levels, at[12]; };
int tg_texture_create(struct tg_ctx *, struct tg_texture *, u32 w, u32 h, const void *rgba, int mip);

enum { TG_TRIANGLES, TG_TRIANGLE_STRIP, TG_TRIANGLE_FAN };
enum { TG_ZERO, TG_ONE, TG_SRC_ALPHA, TG_ONE_MINUS_SRC_ALPHA };				/* (a colour's own alpha; RGB565 has none to keep) */
enum { TG_CULL_NONE, TG_CULL_FRONT, TG_CULL_BACK };

struct tg_state {
	struct tg_shader *vs, *fs, *fs_blend;		/* fs_blend: the same shader compiled with "blend": for blended draws and for all passes but the first */
	float viewport[4], depth_range[2];		/* x, y (from below), width, height (negative: the other way up); near, far */
	int scissor_on, scissor[4];
	int cull, front_cw;
	int depth_test;					/* 0, or GL_LESS with writes. A pass knows only its own depths: see tg_stats.lost_depth */
	int blend, src, dst;
	u32 vs_push[32], fs_push[32];			/* the first 128 bytes of the constant memory */
	const struct tg_bo *vbo[8]; u32 vbo_at[8];
	const struct tg_bo *vs_ubo[4], *fs_ubo[4]; u32 vs_ubo_at[4], fs_ubo_at[4];	/* buffers of constants: their addresses are at bytes 256 .. of the constant memory (Mesa's: driver/mesa) */
	const struct tg_texture *tex[4];		/* set 1, binding 0 .. 3 */
	int tex_coord[4];				/* the location whose two numbers are its place (for the level), or -1 */
};
void tg_target(struct tg_ctx *, const struct tg_bo *frame);				/* before tg_clear(). 640 x 480, RGB565, 2048 bytes a row */
void tg_size(struct tg_ctx *, int w, int h);						/* after tg_target(): another size, up to 1024 x 1024 (viewport and scissor count from its lowest line). The frame has 2048 bytes a row and h rounded up to 32 rows */
void tg_clear(struct tg_ctx *, float r, float g, float b);				/* the whole frame, first of all */
void tg_clear_bits(struct tg_ctx *, u32 pixel);					/* .. to these 16 bits (one half of a picture of 32 bits a pixel) */
int tg_draw(struct tg_ctx *, const struct tg_state *, int mode, u32 first, u32 count, const uint16_t *index);	/* the index is copied; the buffers must stay as they are until tg_flush() */
/* Draw only the tiles (64 x 32) that this frame's triangles touch, not all of the picture: 0 no (the circuit draws one size only), 1 those from the upper left corner on (a pixel shader reads its place),
 * 2 any. Not after a clear: that changes every pixel. */
void tg_part(struct tg_ctx *, int how);
int tg_prepare(struct tg_ctx *);							/* the first half of tg_flush(), if the box is wanted before the picture is read: the vertices; then tg_stats.box is there */
int tg_flush(struct tg_ctx *);								/* 0 or -errno; waits only for the vertices */

struct tg_stats { u32 draws, vertices, launches, triangles, clipped, culled, pairs, passes, kept, lost_depth, kept_depth, tiles; int box[4]; };	/* box: x0, y0, x1, y1 of what may have changed, from the upper left corner; tiles: drawn by all passes; kept: passes that went on with the picture; lost_depth: .. where a depth test had needed the last one's depths (only on circuits without groups); kept_depth: how often the depths were written down for later passes */
const struct tg_stats *tg_stats(const struct tg_ctx *);
#endif
