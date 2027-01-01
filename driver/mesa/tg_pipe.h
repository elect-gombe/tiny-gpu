/* SPDX-License-Identifier: MIT */
/* tiny-gpu inside Mesa. It sits in the software driver (softpipe), which has all of OpenGL: what the GPU can draw is drawn by the GPU, the rest by the CPU as before, into the same picture.
 * TINYGPU=model: the GPU is driver/model; TINYGPU=drm: /dev/dri/renderD128. Without it the software driver is what it was. TINYGPU_DEBUG=1: what the GPU did, and why it did not do the rest.
 * TINYGPU_COPY=0: the circuit's DMA is not used, if there is one. */
#ifndef TG_PIPE_H
#define TG_PIPE_H
#include <stdbool.h>
#include <stdint.h>
struct pipe_screen; struct softpipe_context; struct softpipe_resource; struct pipe_draw_info; struct pipe_draw_start_count_bias; struct tg_pipe; struct tg_variant; struct tg_tex; union pipe_color_union; struct pipe_scissor_state; struct nir_shader;
const char *tg_pipe_name(void);                          /* NULL: not in use */
bool tg_pipe_draw(struct softpipe_context *sp, const struct pipe_draw_info *info, const struct pipe_draw_start_count_bias *draw);     /* false: the CPU has to do it, and may */
void tg_pipe_sync(struct softpipe_context *sp);          /* all that was drawn is in the picture, for the CPU to see */
void tg_pipe_before_clear(struct softpipe_context *sp, unsigned buffers, bool part);
void tg_pipe_after_clear(struct softpipe_context *sp, unsigned buffers, bool part, const union pipe_color_union *color, double depth);
bool tg_pipe_whole_clear(struct softpipe_context *sp, unsigned buffers, unsigned *stencil);     /* only the depth is to be cleared: may the stencil be written too, with the value that it has already? */
void tg_pipe_stencil_is(struct softpipe_context *sp, unsigned stencil);
struct nir_shader *tg_pipe_keep(const struct nir_shader *nir);
struct nir_shader *tg_pipe_keep_tokens(const void *tokens, struct pipe_screen *screen);       /* (Mesa's own shaders, for copies of pictures) */
void tg_pipe_drop_shader(struct softpipe_context *sp, struct nir_shader *nir, struct tg_variant *v);
void tg_pipe_drop_tex(struct tg_tex *t);
struct pipe_box; void tg_pipe_wrote(struct softpipe_resource *r, unsigned level, const struct pipe_box *b);      /* (it counts the timestamp up) */
struct tg_shared; void tg_pipe_drop_shared(struct tg_shared *b);     /* the GPU's hold on a picture that lies in its memory */
void tg_pipe_wait(struct softpipe_context *sp, struct softpipe_resource *r);     /* before the CPU looks at a picture that may be in the GPU's queue, ours or another program's */
/* pictures in the driver's memory, for the DMA and the GPU to read and write (struct tg_mem in tg_pipe.c) */
struct pipe_transfer; struct pipe_resource;
unsigned tg_pipe_pitch(const struct softpipe_resource *r);                  /* rows begin at multiples of it, levels at 64; 0: not such a picture */
bool tg_pipe_memory(struct softpipe_resource *r, unsigned long bytes);     /* r->data is there; false: malloc() it */
bool tg_pipe_free(struct softpipe_resource *r);
void tg_pipe_cpu(struct softpipe_context *sp, struct softpipe_resource *r, unsigned level, unsigned usage, const struct pipe_box *b);     /* before r->data is used (after it, r->data may be another one) */
void tg_pipe_cpu_all(struct softpipe_context *sp);
bool tg_pipe_clears(struct softpipe_context *sp, struct pipe_transfer *x, const uint32_t *pixel);
bool tg_pipe_copy(struct softpipe_context *sp, struct pipe_resource *dst, unsigned dl, unsigned dx, unsigned dy, unsigned dz, struct pipe_resource *src, unsigned sl, const struct pipe_box *b);
void tg_pipe_destroy(struct softpipe_context *sp);
#endif
