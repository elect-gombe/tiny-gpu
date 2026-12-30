/* SPDX-License-Identifier: MIT */
/* see tg_pipe.h */
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include "nir.h"
#include "util/format/u_format.h"
#include "util/u_inlines.h"
#include "util/u_math.h"
#include "util/u_memory.h"
#include "util/u_pack_color.h"
#include "sp_context.h"
#include "sp_flush.h"
#include "sp_screen.h"
#include "sp_state.h"
#include "sp_texture.h"
#include "sp_tile_cache.h"
#include "tg_pipe.h"
#include "tg_nir.h"
#include "ws_model.h"
#include "../user/tg_draw.h"

enum { STREAM = 1 << 20, PARTS = 63, KEEP = 4 };          /* a picture bigger than what the GPU draws at once is drawn in parts: 4096 x 4096 are 16 of 1024 x 1024 or 63 of 640 x 480 */
#define FW ((int)ws->max_w)
#define FH ((int)ws->max_h)
struct tg_variant { struct tg_variant *next; struct tg_key key; struct tg_shader *s; char why[100]; uint8_t on[256]; };       /* on: tg_handed_on(), of a vertex shader */
struct tg_tex { struct tg_tex *next; unsigned stamp; enum pipe_format format; uint8_t swz[4], first, last; struct tg_texture t; };
struct tg_pipe {
   struct tg_ctx *c[2 * PARTS]; struct tg_bo frame[2 * PARTS]; int n, cols, rows; uint64_t drawn; uint16_t fill[2];          /* drawn: the parts with a draw call; the others are filled by the CPU if the picture was cleared */
   struct tg_bo *chunk[256]; int nchunk; u32 used;      /* chunks: the vertices and constants of the draw calls that wait */
   /* part q of the picture (cols x rows of them): c and frame [2 * q] and, if n is 2, [2 * q + 1]. n: 1: the frame is RGB565; 2: the picture has 8 bits a channel, and each half of its pixels is a frame of its own (the GPU's tiles have 16 bits), drawn by programs that work out these bytes */
   bool pending, detached, cleared, zclean, zgpu; union pipe_color_union color; enum pipe_format held_format; struct pipe_resource *held; unsigned held_stamp, held_level, held_layer;     /* held: whose picture the frame is */
   unsigned long npass, ndraw, nsync, ncpu, ntri; struct { char s[100]; unsigned long n; } why[32]; int nwhy;
};

static int mode = -1, debug; static struct tg_winsys *ws; static pthread_mutex_t mx = PTHREAD_MUTEX_INITIALIZER; static struct tg_tex *junk; static int waiting;
static void start(void)
{
   pthread_mutex_lock(&mx);
   if (mode < 0) {
      const char *e = getenv("TINYGPU"), *d = getenv("TINYGPU_DEBUG"); int fd; debug = d ? atoi(d) : 0;
      if (e && !strcmp(e, "model")) ws = tg_winsys_model();
      else if (e && !strcmp(e, "drm") && (fd = open("/dev/dri/renderD128", O_RDWR | O_CLOEXEC)) >= 0) ws = tg_winsys_drm(fd);
      mode = !ws ? 0 : e[0] == 'm' ? 1 : 2;
   }
   pthread_mutex_unlock(&mx);
}
const char *tg_pipe_name(void) { start(); return mode < 1 ? NULL : mode == 1 ? "tinygpu (simulated)" : "tinygpu"; }

static struct tg_pipe *of(struct softpipe_context *sp)
{
   start(); if (mode < 1) return NULL;
   if (!sp->tg) {
      struct tg_pipe *t = CALLOC_STRUCT(tg_pipe); for (int j = 0; j < 2; j++) if (!(t->c[j] = tg_create(ws)) || ws->create(ws, 480 * 2048, TINYGPU_BO_SCANOUT, &t->frame[j])) { FREE(t); return NULL; }
      t->n = t->cols = t->rows = 1; sp->tg = t;
   }
   return sp->tg;
}

#define EACH(t, i) for (int i = 0; i < 2 * (t)->cols * (t)->rows; i++) if (i % 2 < (t)->n)       /* the frames of the picture */
static bool parts(struct tg_pipe *t, int n, unsigned w, unsigned h)        /* .. are there from now on */
{
   t->n = n; t->cols = DIV_ROUND_UP(w, FW); t->rows = DIV_ROUND_UP(h, FH); t->drawn = 0;
   for (int i = 2 * MAX2(KEEP, t->cols * t->rows); i < 2 * PARTS; i++) if (t->c[i]) { tg_destroy(t->c[i]); ws->destroy(ws, &t->frame[i]); t->c[i] = NULL; }      /* (a big picture's are not kept) */
   EACH(t, i) {
      u32 size = 2048 * align(MIN2(h - i / 2 / t->cols * FH, FH), 32);
      if (t->c[i] && t->frame[i].size >= size) continue;
      if (t->c[i]) ws->destroy(ws, &t->frame[i]); else t->c[i] = tg_create(ws);
      if (t->c[i] && !ws->create(ws, size, TINYGPU_BO_SCANOUT, &t->frame[i])) continue;
      if (t->c[i]) tg_destroy(t->c[i]);
      t->c[i] = NULL; if (i < 2 && (!(t->c[i] = tg_create(ws)) || ws->create(ws, 480 * 2048, TINYGPU_BO_SCANOUT, &t->frame[i]))) { fprintf(stderr, "tinygpu: no memory\n"); abort(); }
      t->n = t->cols = t->rows = 1; t->held = NULL; return false;
   }
   return true;
}
static void attach(struct softpipe_context *sp, struct tg_pipe *t) { if (t->detached) sp_tile_cache_set_surface(sp->cbuf_cache[0], &sp->framebuffer.cbufs[0]); t->detached = false; }
static void done(struct tg_pipe *t)                       /* nothing waits any more */
{
   while (t->nchunk > 1) { ws->destroy(ws, t->chunk[--t->nchunk]); FREE(t->chunk[t->nchunk]); } t->used = 0;
   if (!t->pending) return;
   t->pending = false; pthread_mutex_lock(&mx);
   if (!--waiting) for (struct tg_tex *q; (q = junk);) { junk = q->next; ws->destroy(ws, &q->t.bo); FREE(q); }
   pthread_mutex_unlock(&mx);
}
void tg_pipe_drop_tex(struct tg_tex *x)
{
   for (struct tg_tex *n; x; x = n) { n = x->next; pthread_mutex_lock(&mx); if (waiting) x->next = junk, junk = x; else ws->destroy(ws, &x->t.bo), FREE(x); pthread_mutex_unlock(&mx); }
}

static bool eight(enum pipe_format f, uint8_t ch[4])        /* 8 bits a channel: which one each byte is */
{
   const struct util_format_description *d = util_format_description(f); if (d->layout != UTIL_FORMAT_LAYOUT_PLAIN || d->block.bits != 32 || d->nr_channels != 4 || d->colorspace != UTIL_FORMAT_COLORSPACE_RGB) return false;
   memset(ch, 4, 4);
   for (int j = 0; j < 4; j++) { if (d->channel[j].size != 8 || (d->channel[j].type != UTIL_FORMAT_TYPE_VOID && (d->channel[j].type != UTIL_FORMAT_TYPE_UNSIGNED || !d->channel[j].normalized))) return false; if (d->swizzle[j] < 4) ch[d->channel[d->swizzle[j]].shift / 8] = j; }
   return true;
}
/* the picture into the frames, or back */
static bool copy(struct softpipe_context *sp, struct tg_pipe *t, const struct pipe_surface *s, bool back)
{
   unsigned w = pipe_surface_width(s), h = pipe_surface_height(s); struct pipe_transfer *x; uint8_t *m = sp->pipe.texture_map(&sp->pipe, s->texture, s->level, (back ? PIPE_MAP_WRITE : PIPE_MAP_READ) | PIPE_MAP_UNSYNCHRONIZED, &(struct pipe_box){ .z = s->first_layer, .width = w, .height = h, .depth = 1 }, &x); if (!m) return false;
   for (int g = 0; g < t->cols * t->rows; g++) {
      unsigned x0 = g % t->cols * FW, y0 = g / t->cols * FH, pw = MIN2(w - x0, FW), ph = MIN2(h - y0, FH); void *f = t->frame[2 * g].map;
      if (t->n == 1) {
         if (back) util_format_translate(s->format, m, x->stride, x0, y0, PIPE_FORMAT_B5G6R5_UNORM, f, 2048, 0, 0, pw, ph); else util_format_translate(PIPE_FORMAT_B5G6R5_UNORM, f, 2048, 0, 0, s->format, m, x->stride, x0, y0, pw, ph);
      } else for (unsigned y = 0; y < ph; y++) {
         uint32_t *p = (uint32_t *)(m + (size_t)(y0 + y) * x->stride) + x0; uint16_t *a = (uint16_t *)f + 1024 * y, *b = (uint16_t *)t->frame[2 * g + 1].map + 1024 * y;
         if (back) for (unsigned k = 0; k < pw; k++) p[k] = a[k] | (uint32_t)b[k] << 16; else for (unsigned k = 0; k < pw; k++) a[k] = p[k], b[k] = p[k] >> 16;
      }
   }
   sp->pipe.texture_unmap(&sp->pipe, x); return true;
}

void tg_pipe_sync(struct softpipe_context *sp)
{
   struct tg_pipe *t = sp->tg; struct pipe_surface *s = &sp->framebuffer.cbufs[0]; int r = 0;

   if (!t || !t->pending) return;
   if (t->cleared) EACH(t, j) if (!(t->drawn >> j / 2 & 1)) { uint16_t *q = t->frame[j].map; for (u32 k = 0; k < t->frame[j].size / 2; k++) q[k] = t->fill[j % 2]; }
   EACH(t, j) { int e = tg_flush(t->c[j]); r = r ? r : e; } ws->finish(ws); if (r) fprintf(stderr, "tinygpu: a frame was not drawn: %d\n", r);
   EACH(t, j) { if (j % 2 == 0) t->ntri += tg_stats(t->c[j])->triangles; t->npass += tg_stats(t->c[j])->passes; } t->nsync++; t->cleared = false; if (t->zgpu) t->zclean = false; done(t);
   copy(sp, t, s, true); attach(sp, t); t->held = s->texture; t->held_format = s->format; t->held_stamp = softpipe_resource(s->texture)->timestamp; t->held_level = s->level; t->held_layer = s->first_layer;
}

void tg_pipe_before_clear(struct softpipe_context *sp, unsigned buffers, bool part)
{
   struct tg_pipe *t = sp->tg; if (!t || !t->pending) return;
   if (!part && (buffers & PIPE_CLEAR_COLOR0)) { EACH(t, j) tg_clear(t->c[j], 0, 0, 0); done(t); attach(sp, t); if (t->zgpu) t->zclean = false; }       /* (nobody sees what was drawn) */
   else tg_pipe_sync(sp);
}
void tg_pipe_after_clear(struct softpipe_context *sp, unsigned buffers, bool part, const union pipe_color_union *color, double depth)
{
   struct tg_pipe *t = of(sp); if (!t) return;
   if (buffers & PIPE_CLEAR_COLOR0) { t->held = NULL; t->cleared = !part; if (color) t->color = *color; }
   if (buffers & PIPE_CLEAR_DEPTH) t->zclean = !part && depth == 1.0, t->zgpu = false;
}

struct nir_shader *tg_pipe_keep(const struct nir_shader *nir) { start(); return mode > 0 ? nir_shader_clone(NULL, nir) : NULL; }
void tg_pipe_drop_shader(struct softpipe_context *sp, struct nir_shader *nir, struct tg_variant *v)
{
   if (v) tg_pipe_sync(sp);
   for (struct tg_variant *n; v; v = n) { n = v->next; if (v->s) tg_shader_free(sp->tg->c[0], v->s); FREE(v); }
   ralloc_free(nir);
}
void tg_pipe_destroy(struct softpipe_context *sp)
{
   struct tg_pipe *t = sp->tg; if (!t) return;
   if (debug) {
      fprintf(stderr, "tinygpu: %lu draw calls by the GPU (%lu triangles, %lu frames, %lu passes), %lu by the CPU\n", t->ndraw, t->ntri, t->nsync, t->npass, t->ncpu);
      for (int k = 0; k < t->nwhy; k++) fprintf(stderr, "tinygpu:   %6lu %s\n", t->why[k].n, t->why[k].s);
   }
   for (int j = 0; j < 2 * PARTS; j++) if (t->c[j]) tg_clear(t->c[j], 0, 0, 0);
   done(t); for (int j = 2 * PARTS; j--;) if (t->c[j]) { tg_destroy(t->c[j]); ws->destroy(ws, &t->frame[j]); } while (t->nchunk) { ws->destroy(ws, t->chunk[--t->nchunk]); FREE(t->chunk[t->nchunk]); } FREE(t); sp->tg = NULL;
}

static bool not_for_gpu(struct tg_pipe *t, const char *f, ...)
{
   char s[100]; int k; va_list a; va_start(a, f); vsnprintf(s, sizeof s, f, a); va_end(a);
   for (k = 0; k < t->nwhy && strcmp(t->why[k].s, s); k++) ;
   if (k == t->nwhy && k < 32) { strcpy(t->why[k].s, s); t->nwhy++; if (debug > 1) fprintf(stderr, "tinygpu: by the CPU: %s\n", s); }
   if (k < 32) t->why[k].n++;
   if (debug > 2) fprintf(stderr, "tinygpu: draw by the CPU: %s\n", s);
   return false;
}

static struct tg_variant *variant(struct tg_pipe *t, struct tg_variant **l, const nir_shader *nir, const struct tg_key *k)
{
   for (struct tg_variant *v = *l; v; v = v->next) if (!memcmp(&v->key, k, sizeof *k)) return v;
   struct tg_variant *v = CALLOC_STRUCT(tg_variant); size_t n; int ni; uint32_t *f; v->key = *k; v->next = *l; *l = v; f = tg_compile(nir, k, &n, v->why, sizeof v->why, &ni);
   if (f) { v->s = tg_shader_load(t->c[0], f, n); if (!v->s) strcpy(v->why, "a shader that the driver does not load"); free(f); }
   if (nir->info.stage == MESA_SHADER_VERTEX) tg_handed_on(nir, v->on);
   if (debug > 1) fprintf(stderr, "tinygpu: %s shader%s: %d instructions %s\n", nir->info.stage == MESA_SHADER_VERTEX ? "vertex" : "pixel", k->blend ? " (blend)" : "", f ? ni : 0, v->why);
   return v;
}

static void *space(struct tg_pipe *t, u32 n, const struct tg_bo **b, u32 *at)          /* in the buffers of the draw calls that wait */
{
   n = align(n, 32);
   if (!t->nchunk || t->used + n > t->chunk[t->nchunk - 1]->size) {
      struct tg_bo *q; if (t->nchunk == ARRAY_SIZE(t->chunk) || !(q = CALLOC_STRUCT(tg_bo))) return NULL;
      if (ws->create(ws, MAX2(n, STREAM), 0, q)) { FREE(q); return NULL; }
      t->chunk[t->nchunk++] = q; t->used = 0;
   }
   *b = t->chunk[t->nchunk - 1]; *at = t->used; t->used += n; return (char *)(*b)->map + *at;
}

/* a texture as the shaders want it: RGBA8, its levels one behind the other; made again when somebody wrote to it */
static const struct tg_texture *texture(struct softpipe_context *sp, struct pipe_sampler_view *v, bool mip)
{
   struct softpipe_resource *r = softpipe_resource(v->texture); uint8_t z[4] = { v->swizzle_r, v->swizzle_g, v->swizzle_b, v->swizzle_a }; unsigned first = v->u.tex.first_level, last = mip ? MIN2(v->u.tex.last_level, first + 11) : first; struct tg_tex *x; u32 at = 0;

   for (x = r->tg; x; x = x->next) if (x->format == v->format && !memcmp(x->swz, z, 4) && x->first == first && x->last == last) break;
   if (x && x->stamp == r->timestamp) return &x->t;
   if (sp->tg->pending) tg_pipe_sync(sp);                 /* (draw calls that wait want the old one) */
   if (!x) {
      if (!(x = CALLOC_STRUCT(tg_tex))) return NULL;
      x->format = v->format; memcpy(x->swz, z, 4); x->first = first; x->last = last; x->t.w = u_minify(r->base.width0, first); x->t.h = u_minify(r->base.height0, first); x->t.levels = last - first + 1;
      for (unsigned l = first; l <= last; l++) x->t.at[l - first] = at, at = align(at + 4 * u_minify(r->base.width0, l) * u_minify(r->base.height0, l), 32);
      if (ws->create(ws, at, 0, &x->t.bo)) { FREE(x); return NULL; }
      x->next = r->tg; r->tg = x;
   }
   for (unsigned l = first; l <= last; l++) {
      unsigned w = u_minify(r->base.width0, l), h = u_minify(r->base.height0, l); struct pipe_transfer *q; uint8_t *d = (uint8_t *)x->t.bo.map + x->t.at[l - first];
      const void *m = sp->pipe.texture_map(&sp->pipe, v->texture, l, PIPE_MAP_READ, &(struct pipe_box){ .z = v->u.tex.first_layer, .width = w, .height = h, .depth = 1 }, &q); if (!m) return NULL;
      util_format_read_4ub(v->format, d, 4 * w, m, q->stride, 0, 0, w, h); sp->pipe.texture_unmap(&sp->pipe, q);
      if (z[0] != 0 || z[1] != 1 || z[2] != 2 || z[3] != 3) for (u32 k = 0; k < w * h; k++, d += 4) { uint8_t p[6] = { d[0], d[1], d[2], d[3], 0, 255 }; for (int j = 0; j < 4; j++) d[j] = p[z[j] < 6 ? z[j] : 4]; }
   }
   x->stamp = r->timestamp; return &x->t;
}

static int factor(unsigned f) { return f == PIPE_BLENDFACTOR_ONE ? TG_ONE : f == PIPE_BLENDFACTOR_ZERO ? TG_ZERO : f == PIPE_BLENDFACTOR_SRC_ALPHA ? TG_SRC_ALPHA : f == PIPE_BLENDFACTOR_INV_SRC_ALPHA ? TG_ONE_MINUS_SRC_ALPHA : -1; }

/* is this number of the vertices the same at the three corners of every triangle? */
static bool level(const struct tg_state *s, const struct tg_key *k, int attr, int comp, int prim, const void *src, unsigned size, uint32_t lo, uint32_t count)
{
   int kind = k->attr[attr].kind; if (!kind || !k->attr[attr].stride || (kind < 5 && comp >= kind)) return true;
   const struct tg_bo *b = s->vbo[k->attr[attr].vb]; const uint8_t *m = (const uint8_t *)b->map + s->vbo_at[k->attr[attr].vb] + k->attr[attr].at + (kind == 5 ? comp : 4 * comp); uint32_t a = 0;
   for (uint32_t j = 0; j < count; j++) {
      uint32_t i = !size ? j : (size == 1 ? ((const uint8_t *)src)[j] : size == 2 ? ((const uint16_t *)src)[j] : ((const uint32_t *)src)[j]) - lo, x = 0; memcpy(&x, m + (size_t)k->attr[attr].stride * i, kind == 5 ? 1 : 4);
      if (!j || (prim == TG_TRIANGLES && j % 3 == 0)) a = x; else if (x != a) return false;
   }
   return true;
}

static bool try(struct softpipe_context *sp, struct tg_pipe *t, const struct pipe_draw_info *info, const struct pipe_draw_start_count_bias *dr)
{
#define CPU(...) return not_for_gpu(t, __VA_ARGS__)
   const struct pipe_framebuffer_state *fb = &sp->framebuffer; const struct pipe_surface *cb = &fb->cbufs[0]; const struct pipe_rasterizer_state *ra = sp->rasterizer; const struct pipe_depth_stencil_alpha_state *zs = sp->depth_stencil; const struct pipe_viewport_state *vp = &sp->viewports[0];
   const nir_shader *vn = sp->vs->nir, *fn = sp->fs ? sp->fs->nir : NULL; struct tg_state s; struct tg_key vk, fk; int prim = info->mode == MESA_PRIM_TRIANGLES ? TG_TRIANGLES : info->mode == MESA_PRIM_TRIANGLE_STRIP ? TG_TRIANGLE_STRIP : info->mode == MESA_PRIM_TRIANGLE_FAN ? TG_TRIANGLE_FAN : -1;

   if (prim < 0) CPU("primitive %d", info->mode);
   if (!vn || !fn || sp->gs) CPU("no NIR of a shader, or a geometry shader");
   if (fb->nr_cbufs != 1 || !cb->texture || cb->first_layer != cb->last_layer) CPU("%d pictures at once", fb->nr_cbufs);
   if (cb->texture->nr_samples > 1 || DIV_ROUND_UP(pipe_surface_width(cb), FW) * DIV_ROUND_UP(pipe_surface_height(cb), FH) > PARTS) CPU("a picture of %u x %u", pipe_surface_width(cb), pipe_surface_height(cb));
   if ((pipe_surface_width(cb) > FW || pipe_surface_height(cb) > FH) && BITSET_TEST(fn->info.system_values_read, SYSTEM_VALUE_FRAG_COORD)) CPU("a place on the screen in a picture of %u x %u", pipe_surface_width(cb), pipe_surface_height(cb));
   uint8_t ch[4]; int planes = util_format_has_alpha(cb->format) && eight(cb->format, ch) ? 2 : 1;      /* (without alpha 16 bits will do: the screen has no more) */
   if ((util_format_has_alpha(cb->format) && planes == 1) || util_format_is_pure_integer(cb->format) || util_format_is_srgb(cb->format) || util_format_is_float(cb->format)) CPU("a picture of %s", util_format_short_name(cb->format));
   if (info->instance_count != 1 || info->primitive_restart) CPU("instances or a restart index");
   if (sp->active_query_count || sp->num_so_targets) CPU("a query or transform feedback");
   if (ra->fill_front != PIPE_POLYGON_MODE_FILL || ra->fill_back != PIPE_POLYGON_MODE_FILL || ra->offset_tri || ra->poly_stipple_enable || ra->poly_smooth || ra->rasterizer_discard || ra->clip_plane_enable || ra->clip_halfz || !ra->depth_clip_near || !ra->half_pixel_center || ra->light_twoside) CPU("a mode of drawing triangles");
   if ((ra->flatshade && fn->info.inputs_read & (VARYING_BIT_COL0 | VARYING_BIT_COL1)) || (!ra->flatshade_first && fn->info.inputs_read && ({ bool f = false; nir_foreach_shader_in_variable(v, fn) f |= v->data.interpolation == INTERP_MODE_FLAT; f; }))) CPU("flat colours of the last corner");
   if (vp->scale[0] <= 0 || ra->cull_face == PIPE_FACE_FRONT_AND_BACK) CPU("a viewport or culling");
   if (sp->blend->logicop_enable || sp->blend->alpha_to_coverage || (sp->blend->rt[0].colormask & (util_format_has_alpha(cb->format) ? 15 : 7)) != (util_format_has_alpha(cb->format) ? 15 : 7)) CPU("a mask of colours");
   if (zs->alpha_enabled || zs->stencil[0].enabled || zs->depth_bounds_test) CPU("a stencil or alpha test");
   bool z = zs->depth_enabled && fb->zsbuf.texture && !(zs->depth_func == PIPE_FUNC_ALWAYS && !zs->depth_writemask);
   if (z && (zs->depth_func != PIPE_FUNC_LESS || !zs->depth_writemask)) CPU("depth function %d%s", zs->depth_func, zs->depth_writemask ? "" : " without writes");
   if (z && !t->zclean) CPU("depths that are not there any more");

   memset(&s, 0, sizeof s); memset(&vk, 0, sizeof vk); memset(&fk, 0, sizeof fk);
   s.viewport[0] = vp->translate[0] - vp->scale[0]; s.viewport[2] = 2 * vp->scale[0]; s.viewport[3] = -2 * vp->scale[1]; s.viewport[1] = vp->scale[1] - vp->translate[1]; s.depth_range[0] = vp->translate[2] - vp->scale[2]; s.depth_range[1] = vp->translate[2] + vp->scale[2];
   int x0 = 0, y0 = 0, x1 = pipe_surface_width(cb), y1 = pipe_surface_height(cb);
   if (ra->scissor) { const struct pipe_scissor_state *c = &sp->scissors[0]; x0 = c->minx; y0 = c->miny; x1 = MIN2(x1, (int)c->maxx); y1 = MIN2(y1, (int)c->maxy); }
   if (x0 >= x1 || y0 >= y1) return true;
   s.scissor_on = 1;   /* (.. for each part below) */
   s.cull = ra->cull_face == PIPE_FACE_NONE ? TG_CULL_NONE : ra->cull_face == PIPE_FACE_FRONT ? TG_CULL_FRONT : TG_CULL_BACK; s.front_cw = !ra->front_ccw; s.depth_test = z;
   const struct pipe_rt_blend_state *b = &sp->blend->rt[0];
   if (b->blend_enable) { int f = factor(b->rgb_src_factor), g = factor(b->rgb_dst_factor); if (b->rgb_func != PIPE_BLEND_ADD || f < 0 || g < 0) CPU("blending %d: %d, %d", b->rgb_func, b->rgb_src_factor, b->rgb_dst_factor); s.blend = !(f == TG_ONE && g == TG_ZERO); s.src = f; s.dst = g;
      if (util_format_has_alpha(cb->format)) { int h = factor(b->alpha_src_factor), i = factor(b->alpha_dst_factor); if (b->alpha_func != PIPE_BLEND_ADD || h < 0 || i < 0) CPU("blending of alpha %d: %d, %d", b->alpha_func, b->alpha_src_factor, b->alpha_dst_factor); if (h != f || i != g) fk.alpha = 1, fk.asrc = h, fk.adst = i, s.blend = 1; } }

   /* textures */
   for (unsigned u = 0; u < 32; u++) {
      if (!BITSET_TEST(fn->info.textures_used, u)) continue;
      const struct pipe_sampler_view *v = u < 4 ? sp->sampler_views[MESA_SHADER_FRAGMENT][u] : NULL; const struct pipe_sampler_state *q = u < 4 ? sp->samplers[MESA_SHADER_FRAGMENT][u] : NULL; if (!v || !v->texture || !q) CPU("a texture that is not there, or more than 4");
      if ((v->texture->target != PIPE_TEXTURE_2D && v->texture->target != PIPE_TEXTURE_RECT) || q->compare_mode || q->unnormalized_coords || util_format_is_pure_integer(v->format) || util_format_is_depth_or_stencil(v->format) || util_format_is_srgb(v->format)) CPU("a texture of another kind");
      if (u_minify(v->texture->width0, v->u.tex.first_level) > 4096 || u_minify(v->texture->height0, v->u.tex.first_level) > 4096) CPU("a texture of more than 4096 texels");
      unsigned w[2] = { q->wrap_s, q->wrap_t }; for (int j = 0; j < 2; j++) if (w[j] != PIPE_TEX_WRAP_REPEAT && w[j] != PIPE_TEX_WRAP_CLAMP_TO_EDGE) CPU("texture wrap mode %u", w[j]);
      fk.samp[u].wrap_s = w[0] == PIPE_TEX_WRAP_REPEAT; fk.samp[u].wrap_t = w[1] == PIPE_TEX_WRAP_REPEAT; fk.samp[u].linear = q->min_img_filter == PIPE_TEX_FILTER_LINEAR || q->mag_img_filter == PIPE_TEX_FILTER_LINEAR; s.tex_coord[u] = -1;
      if (v->texture == cb->texture) CPU("a texture that is the picture itself");
   }

   /* which vertices */
   uint32_t lo = dr->start, hi = dr->start + dr->count - 1; uint16_t *ix = NULL; const uint8_t *src = NULL; bool ok = false;
   if (info->index_size) {
      src = info->has_user_indices ? info->index.user : softpipe_resource_data(info->index.resource); src += (size_t)dr->start * info->index_size; lo = ~0u; hi = 0; if (!info->has_user_indices && ((uint64_t)dr->start + dr->count) * info->index_size > info->index.resource->width0) CPU("indices behind their buffer");
#define IX(k) (info->index_size == 1 ? src[k] : info->index_size == 2 ? ((const uint16_t *)src)[k] : ((const uint32_t *)src)[k])
      for (unsigned k = 0; k < dr->count; k++) { uint32_t i = IX(k); lo = MIN2(lo, i); hi = MAX2(hi, i); }
   }
   if (hi - lo > 65535) CPU("more than 65536 vertices");
   int64_t base = (int64_t)lo + (info->index_size ? dr->index_bias : 0); if (base < 0) CPU("vertices before their buffer");
   if (base && BITSET_TEST(vn->info.system_values_read, SYSTEM_VALUE_VERTEX_ID)) CPU("a vertex number that is not the place in the buffer");

   /* begin: the picture as it is */
   bool same = t->held == cb->texture && t->held_stamp == softpipe_resource(cb->texture)->timestamp && t->held_format == cb->format && t->held_level == cb->level && t->held_layer == cb->first_layer;
   if (!t->pending) {
      if (!t->cleared && !same) {
         softpipe_flush(&sp->pipe, 0, NULL); if (!parts(t, planes, pipe_surface_width(cb), pipe_surface_height(cb))) CPU("no room for a picture"); if (!copy(sp, t, cb, false)) return false;
      }
      if (!parts(t, planes, pipe_surface_width(cb), pipe_surface_height(cb))) CPU("no room for a picture");
      union util_color uc; util_pack_color(t->color.f, planes == 2 ? cb->format : PIPE_FORMAT_B5G6R5_UNORM, &uc); t->fill[0] = uc.ui[0]; t->fill[1] = uc.ui[0] >> 16;
      EACH(t, j) { tg_target(t->c[j], &t->frame[j]); tg_size(t->c[j], MIN2(pipe_surface_width(cb) - j / 2 % t->cols * FW, FW), MIN2(pipe_surface_height(cb) - j / 2 / t->cols * FH, FH)); if (t->cleared && planes == 1) tg_clear(t->c[j], t->color.f[0], t->color.f[1], t->color.f[2]); else if (t->cleared) tg_clear_bits(t->c[j], uc.ui[0] >> 16 * (j % 2)); }
   }
   for (unsigned u = 0; u < 4; u++) if (BITSET_TEST(fn->info.textures_used, u)) {
      bool was = t->pending; if (!(s.tex[u] = texture(sp, sp->sampler_views[MESA_SHADER_FRAGMENT][u], sp->samplers[MESA_SHADER_FRAGMENT][u]->min_mip_filter != PIPE_TEX_MIPFILTER_NONE))) CPU("no room for a texture");
      if (was && !t->pending) u = ~0u;                    /* (what waited is drawn; the ones before are there) */
   }

   /* vertices: as they are if the shader can read them, else as floats */
   int nvb = 0, slot[PIPE_MAX_ATTRIBS]; memset(slot, -1, sizeof slot); uint32_t n = hi - lo + 1;
   for (unsigned a = 0; a < sp->velems->count && a < 16; a++) {
      const struct pipe_vertex_element *e = &sp->velems->velem[a]; const struct pipe_vertex_buffer *vb = &sp->vertex_buffer[e->vertex_buffer_index]; unsigned vi = e->vertex_buffer_index, stride = e->src_stride; if (!(vn->info.inputs_read) || vi >= sp->num_vertex_buffers) continue;
      if (e->instance_divisor) CPU("a number for each instance");
      const uint8_t *from = vb->is_user_buffer ? vb->buffer.user : vb->buffer.resource ? softpipe_resource_data(vb->buffer.resource) : NULL; if (!from) CPU("no vertex buffer"); size_t have = vb->is_user_buffer ? SIZE_MAX : vb->buffer.resource->width0; size_t begin = (size_t)vb->buffer_offset + (size_t)stride * base;
      int kind = e->src_format == PIPE_FORMAT_R32_FLOAT ? 1 : e->src_format == PIPE_FORMAT_R32G32_FLOAT ? 2 : e->src_format == PIPE_FORMAT_R32G32B32_FLOAT ? 3 : e->src_format == PIPE_FORMAT_R32G32B32A32_FLOAT ? 4 : e->src_format == PIPE_FORMAT_R8G8B8A8_UNORM ? 5 : 0; unsigned size = util_format_get_blocksize(e->src_format);
      if (util_format_is_pure_integer(e->src_format)) CPU("whole numbers as a vertex' input");
      if (begin + e->src_offset + (size_t)stride * (n - 1) + size > have) CPU("vertices behind their buffer");
      if (kind && !(stride & 3) && !(e->src_offset & 3) && e->src_offset + size <= MAX2(stride, 64) && stride < 65536) {
         if (slot[vi] < 0 || ({ size_t need = e->src_offset + (size_t)stride * (n - 1) + size; need > (size_t)s.vbo[slot[vi]]->size - s.vbo_at[slot[vi]]; })) {
            size_t len = stride ? (size_t)stride * n + 64 : 256; if (nvb == 8) CPU("more than 8 vertex buffers"); if (!vb->is_user_buffer) len = MIN2(len, have - begin); else { len = 0; for (unsigned g = 0; g < sp->velems->count; g++) if (sp->velems->velem[g].vertex_buffer_index == vi) len = MAX2(len, sp->velems->velem[g].src_offset + (size_t)stride * (n - 1) + util_format_get_blocksize(sp->velems->velem[g].src_format)); }
            void *d = space(t, len, &s.vbo[nvb], &s.vbo_at[nvb]); if (!d) CPU("no room for vertices"); memcpy(d, from + begin, len); slot[vi] = nvb++;
         }
         vk.attr[a].kind = kind; vk.attr[a].vb = slot[vi]; vk.attr[a].at = e->src_offset; vk.attr[a].stride = stride;
      } else {
         if (nvb == 8) CPU("more than 8 vertex buffers");
         float *d = space(t, 16 * n, &s.vbo[nvb], &s.vbo_at[nvb]); if (!d) CPU("no room for vertices");
         for (uint32_t k = 0; k < n; k++) util_format_unpack_rgba(e->src_format, d + 4 * k, from + begin + e->src_offset + (size_t)stride * k, 1);
         vk.attr[a].kind = 4; vk.attr[a].vb = nvb++; vk.attr[a].stride = 16;
      }
   }
   for (int g = 0; g < 2; g++) {
      const nir_shader *q = g ? fn : vn; int st = g ? MESA_SHADER_FRAGMENT : MESA_SHADER_VERTEX; if (q->info.num_ubos > 4) CPU("more than 4 buffers of constants");
      for (int k = 0; k < 4; k++) {
         const struct tgsi_exec_consts_info *m = &sp->mapped_constants[st][k]; void *d; if (!m->ptr || !m->size || k >= MAX2(q->info.num_ubos, 1)) continue;
         if (!(d = space(t, m->size, (g ? s.fs_ubo : s.vs_ubo) + k, (g ? s.fs_ubo_at : s.vs_ubo_at) + k))) CPU("no room for constants");
         memcpy(d, m->ptr, m->size);
      }
   }
   struct tg_variant *vv = variant(t, &sp->vs->tg, vn, &vk), *fv[2], *fb_[2];
   if (dr->count <= 1024) for (int l = 0; l < 64; l++) if (fn->info.inputs_read >> l & 1) for (int j = 0; j < 4; j++) {      /* (a triangle has room for few numbers; one that does not change takes 1, not 3) */
      int on = vv->on[4 * l + j]; if (on == 255 || (on && level(&s, &vk, (on - 1) / 4, (on - 1) % 4, prim, src, info->index_size, lo, dr->count))) fk.flat[l / 8] |= 1u << (4 * (l % 8) + j);
   }
   for (int j = 0; j < planes; j++) {
      struct tg_key k = fk; k.half = planes == 2; if (k.half) memcpy(k.ch, ch + 2 * j, 2); if (!k.half || (k.ch[0] != 3 && k.ch[1] != 3)) k.alpha = k.asrc = k.adst = 0;
      struct tg_key p = k; p.alpha = p.asrc = p.adst = 0; k.blend = 1; k.keep = z && s.blend; fv[j] = variant(t, &sp->fs->tg, fn, &p); fb_[j] = variant(t, &sp->fs->tg, fn, &k);
      if (!vv->s || !fv[j]->s || !fb_[j]->s) CPU("%s shader: %.80s", !vv->s ? "vertex" : "pixel", !vv->s ? vv->why : !fv[j]->s ? fv[j]->why : fb_[j]->why);
   }
   s.vs = vv->s;
   if (info->index_size) { if (!(ix = malloc(2 * dr->count))) return false; for (unsigned k = 0; k < dr->count; k++) ix[k] = IX(k) - lo; }
   ok = true; float vx = s.viewport[0], vy = s.viewport[1];
   for (int g = 0; g < t->cols * t->rows && ok; g++) {      /* what is seen of it in each part of the picture */
      int ox = g % t->cols * FW, oy = g / t->cols * FH, a0 = MAX2(x0 - ox, 0), b0 = MAX2(y0 - oy, 0), a1 = MIN2(x1 - ox, FW), b1 = MIN2(y1 - oy, FH), ph = MIN2((int)pipe_surface_height(cb) - oy, FH); if (a0 >= a1 || b0 >= b1) continue;
      t->drawn |= 1ull << g;
      s.viewport[0] = vx - ox; s.viewport[1] = ph + vy + oy; s.scissor[0] = a0; s.scissor[1] = ph - b1; s.scissor[2] = a1 - a0; s.scissor[3] = b1 - b0;
      for (int j = 0; j < planes && ok; j++) { s.fs = fv[j]->s; s.fs_blend = fb_[j]->s; ok = !tg_draw(t->c[2 * g + j], &s, prim, 0, dr->count, ix); }
   }
   free(ix); if (!ok) CPU("tg_draw refuses it");
   if (!t->pending) { t->pending = true; pthread_mutex_lock(&mx); waiting++; pthread_mutex_unlock(&mx); }
   if (!t->detached) { sp_tile_cache_set_surface(sp->cbuf_cache[0], &(struct pipe_surface){ 0 }); t->detached = true; }
   if (z) t->zgpu = true;
   sp->dirty_render_cache = true; t->ndraw++; return true;
}

static void say(struct softpipe_context *sp, const struct pipe_draw_info *info, const struct pipe_draw_start_count_bias *dr)      /* TINYGPU_DEBUG=3: each draw call: where, and what with */
{
   const struct pipe_surface *cb = &sp->framebuffer.cbufs[0]; const struct pipe_scissor_state *c = &sp->scissors[0]; const struct pipe_vertex_element *e = &sp->velems->velem[0]; const struct pipe_vertex_buffer *vb = &sp->vertex_buffer[e->vertex_buffer_index];
   const uint8_t *v = vb->is_user_buffer ? vb->buffer.user : vb->buffer.resource ? softpipe_resource_data(vb->buffer.resource) : NULL;
   fprintf(stderr, "tinygpu: draw: picture %p %u x %u, primitive %d, %u%s from %u, blend %d (%d %d), scissor %d %u,%u-%u,%u, viewport %g %g %g %g;", (void *)cb->texture, pipe_surface_width(cb), pipe_surface_height(cb), info->mode, dr->count, info->index_size ? " numbers" : "", dr->start,
      sp->blend->rt[0].blend_enable, sp->blend->rt[0].rgb_src_factor, sp->blend->rt[0].rgb_dst_factor, sp->rasterizer->scissor, c->minx, c->miny, c->maxx, c->maxy, sp->viewports[0].scale[0], sp->viewports[0].translate[0], sp->viewports[0].scale[1], sp->viewports[0].translate[1]);
   for (unsigned u = 0; u < 2; u++) if (BITSET_TEST(sp->fs->nir->info.textures_used, u) && sp->sampler_views[MESA_SHADER_FRAGMENT][u]) { const struct pipe_sampler_view *w = sp->sampler_views[MESA_SHADER_FRAGMENT][u]; fprintf(stderr, " texture %u: %u x %u %s", u, w->texture->width0, w->texture->height0, util_format_short_name(w->format)); }
   const uint8_t *src = !info->index_size ? NULL : info->has_user_indices ? info->index.user : softpipe_resource_data(info->index.resource); if (src) src += (size_t)dr->start * info->index_size;
   for (unsigned k = 0; v && k < MIN2(dr->count, 24); k++) { uint32_t i = src ? IX(k) + dr->index_bias : dr->start + k; float p[4]; util_format_unpack_rgba(e->src_format, p, v + vb->buffer_offset + e->src_offset + (size_t)e->src_stride * i, 1); fprintf(stderr, " %g,%g", p[0], p[1]); }
   fprintf(stderr, "\n");
}

bool tg_pipe_draw(struct softpipe_context *sp, const struct pipe_draw_info *info, const struct pipe_draw_start_count_bias *dr)
{
   struct tg_pipe *t = of(sp); if (!t) return false;
   if (try(sp, t, info, dr)) { if (debug > 2) say(sp, info, dr); return true; }
   if (t->zgpu && sp->depth_stencil->depth_enabled) not_for_gpu(t, "WRONG: the CPU does not have the GPU's depths");
   tg_pipe_sync(sp); if (!t->pending) t->used = 0; t->held = NULL; t->cleared = false; if (sp->depth_stencil->depth_writemask && sp->depth_stencil->depth_enabled) t->zclean = false;
   t->ncpu++; return false;
}
