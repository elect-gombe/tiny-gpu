/* SPDX-License-Identifier: MIT */
/* tiny-gpu inside Mesa. It sits in the software driver (softpipe), which has all of OpenGL: what the GPU can draw is drawn by the GPU, the rest by the CPU as before, into the same picture.
 * TINYGPU=model: the GPU is driver/model; TINYGPU=drm: /dev/dri/renderD128. Without it the software driver is what it was. TINYGPU_DEBUG=1: what the GPU did, and why it did not do the rest. */
#ifndef TG_PIPE_H
#define TG_PIPE_H
#include <stdbool.h>
#include <stdint.h>
struct softpipe_context; struct softpipe_resource; struct pipe_draw_info; struct pipe_draw_start_count_bias; struct tg_pipe; struct tg_variant; struct tg_tex; union pipe_color_union; struct pipe_scissor_state; struct nir_shader;
const char *tg_pipe_name(void);                          /* NULL: not in use */
bool tg_pipe_draw(struct softpipe_context *sp, const struct pipe_draw_info *info, const struct pipe_draw_start_count_bias *draw);     /* false: the CPU has to do it, and may */
void tg_pipe_sync(struct softpipe_context *sp);          /* all that was drawn is in the picture, for the CPU to see */
void tg_pipe_before_clear(struct softpipe_context *sp, unsigned buffers, bool part);
void tg_pipe_after_clear(struct softpipe_context *sp, unsigned buffers, bool part, const union pipe_color_union *color, double depth);
struct nir_shader *tg_pipe_keep(const struct nir_shader *nir);
void tg_pipe_drop_shader(struct softpipe_context *sp, struct nir_shader *nir, struct tg_variant *v);
void tg_pipe_drop_tex(struct tg_tex *t);
void tg_pipe_destroy(struct softpipe_context *sp);
#endif
