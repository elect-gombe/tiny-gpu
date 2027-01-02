/* SPDX-License-Identifier: MIT */
/* see tg_pipe.h */
#include <errno.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <sys/ioctl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>
#include "nir.h"
#include "nir/tgsi_to_nir.h"
#include "nir_serialize.h"
#include "util/blob.h"
#include "util/disk_cache.h"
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
#include "frontend/sw_winsys.h"
#include "frontend/winsys_handle.h"
#include "tg_pipe.h"
#include "tg_nir.h"
#include "ws_model.h"
#include "../user/tg_draw.h"
#include "../user/tg_2d.h"

enum { STREAM = 1 << 20, PARTS = 63, KEEP = 4 };          /* a picture bigger than what the GPU draws at once is drawn in parts: 4096 x 4096 are 16 of 1024 x 1024 or 63 of 640 x 480 */
#define FW ((int)ws->max_w)
#define FH ((int)ws->max_h)
struct tg_variant { struct tg_variant *next; struct tg_key key; struct tg_shader *s; char why[100]; uint8_t on[256]; nir_shader *plain; bool named; blake3_hash name; };       /* on: tg_handed_on(), of a vertex shader; name: of the shader, all its variants have the same */
struct tg_box { unsigned level; int x0, y0, x1, y1; };
struct tg_tex { struct tg_tex *next; unsigned stamp, layer; enum pipe_format format; uint8_t swz[4], first, last; bool all, alias; int nbox; struct tg_box box[8]; unsigned long round, filled; struct tg_texture t; };       /* all, box: written since the copy was made; round: when it was used last (0: never); filled: the last job of the DMA that writes into it; alias: the buffer is somebody else's */
/* With a DMA that merges (TG_MORE_MERGE; TINYGPU_COPY=0: as without it) a picture of 8 bits a channel lies in a buffer of the driver from the start: softpipe_resource.data is its map. So the DMA puts what the GPU has
 * drawn there, the GPU reads it from there as a texture if the bytes have the order it wants, and the CPU sees it where it always was, after it has waited (tg_pipe_cpu). */
struct tg_mem { struct tg_tex *x, *old; unsigned long old_at, wrote, read; unsigned id; bool apart; };       /* x: the buffer, behind it (next) aliases: views of it; old: the one before, that the GPU may still read until picture old_at is done; wrote, read: the jobs of the DMA, as sent;
   apart: the CPU writes to it while the GPU reads it: from then on the GPU gets copies, as from pictures that lie elsewhere */
struct tg_shared { struct tg_shared *next; struct tg_bo b; int refs; };        /* pictures of the screen and of windows: they lie in the GPU's memory, and it draws straight into them */
struct tg_pipe {
   struct tg_ctx *c[2 * PARTS]; struct tg_bo frame[2 * PARTS]; int n, cols, rows; uint64_t drawn; uint16_t fill[2];          /* drawn: the parts with a draw call; the others are filled by the CPU if the picture was cleared */
   struct tg_bo *chunk[256], *spare; int nchunk; unsigned long spare_at, nwait; u32 used;      /* chunks: the vertices and constants of the draw calls that wait; spare: the one of the picture before, which the GPU may still read */
   struct there { struct pipe_resource *r; unsigned stamp, stride; size_t lead, end; const struct tg_bo *b; u32 at; } there[4], con[2][4]; unsigned nthere;      /* what was copied into them last, vertices (a hold on the buffer) and constants: often the next draw call wants the same */
   /* part q of the picture (cols x rows of them): c and frame [2 * q] and, if n is 2, [2 * q + 1]. n: 1: the frame is RGB565; 2: the picture has 8 bits a channel, and each half of its pixels is a frame of its own (the GPU's tiles have 16 bits), drawn by programs that work out these bytes */
   bool wide, pending, detached, cleared, zclean, zgpu, load, place, direct; union pipe_color_union color; enum pipe_format held_format; struct pipe_resource *held; unsigned clear_stamp, held_stamp, held_level, held_layer, held_id;     /* held: whose picture the frame is; load: the picture is read into the frame only when it is known where something is drawn; place: a shader reads its place in the picture */
   struct tg_2d *two; struct tg_shared *flat; unsigned nflat;      /* flat: the draw calls that wait are rectangles, in the list of two, for this picture (see flat() below) */
   unsigned long npass, ntile, nall, ndraw, nsync, ncpu, ntri; struct { char s[100]; unsigned long n; } why[32]; int nwhy;
};

static struct tg_shared *shared, none; static int mode = -1, debug, whole; static struct tg_winsys *ws; static pthread_mutex_t mx = PTHREAD_MUTEX_INITIALIZER; static struct tg_tex *junk; static int waiting; static bool dma, half, pad;       /* half: .. and it can take pixels apart (TG_MORE_HALF) */
static void pixels(void);
static void start(void)
{
   pthread_mutex_lock(&mx);
   if (mode < 0) {
      const char *e = getenv("TINYGPU"), *d = getenv("TINYGPU_DEBUG"); int fd; debug = d ? atoi(d) : 0; whole = !!getenv("TINYGPU_WHOLE");      /* (all of the picture each time, to compare) */
      if (e && !strcmp(e, "model")) ws = tg_winsys_model();
      else if (e && !strcmp(e, "drm") && (fd = open("/dev/dri/renderD128", O_RDWR | O_CLOEXEC)) >= 0) ws = tg_winsys_drm(fd);
      mode = !ws ? 0 : e[0] == 'm' ? 1 : 2; if (ws) tg_more = (ws->more & 3) | (ws->more & TG_MORE_LD2 ? 4 : 0) | (ws->more & TG_MORE_ST2 ? 8 : 0) | (ws->more & TG_MORE_LONG ? 16 : 0) | (ws->more & TG_MORE_FUNCTIONS ? 32 : 0);
      const char *c = getenv("TINYGPU_COPY"); if (ws && c && !atoi(c)) ws->more &= ~(TG_MORE_COPY | TG_MORE_MERGE | TG_MORE_HALF); dma = ws && ws->more & TG_MORE_COPY && ws->more & TG_MORE_MERGE; half = dma && ws->more & TG_MORE_HALF; pad = getenv("TINYGPU_PAD") && atoi(getenv("TINYGPU_PAD")); if (debug && ws) atexit(pixels);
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
      u32 size = 2048 * (FH == 480 ? 480 : align(MIN2(h - i / 2 / t->cols * FH, FH), 32));      /* (a circuit of one size writes all of it) */
      if (t->c[i] && t->frame[i].size >= size) continue;
      if (t->c[i]) ws->destroy(ws, &t->frame[i]); else t->c[i] = tg_create(ws);
      if (t->c[i] && !ws->create(ws, size, TINYGPU_BO_SCANOUT, &t->frame[i])) continue;
      if (t->c[i]) tg_destroy(t->c[i]);
      t->c[i] = NULL; if (i < 2 && (!(t->c[i] = tg_create(ws)) || ws->create(ws, 480 * 2048, TINYGPU_BO_SCANOUT, &t->frame[i]))) { fprintf(stderr, "tinygpu: no memory\n"); abort(); }
      t->n = t->cols = t->rows = 1; t->held = NULL; return false;
   }
   return true;
}
/* The queue: a picture that the GPU draws in its own memory is not waited for. sent, fin: how many such pictures went to the kernel, and how many are known to be done (it does them in order) */
static unsigned long sent, fin, round_now = 1, ended[8], ntexel, nby[10]; enum { MERGED, SPLIT, CLEARED, MOVED, D_MERGED, D_COPIED, D_SWAPPED, D_FILLED, D_SPLIT, D_ROUND };      /* round_now: goes up each time when no draw calls wait; ended[k]: how many pictures were sent when round k was over; nby: pixels by the CPU, by the DMA */
static void gone(struct tg_tex *x) { if (!x->alias) ws->destroy(ws, &x->t.bo); FREE(x); }
static void pixels(void)
{
   fprintf(stderr, "tinygpu: thousands of pixels in all: by the CPU: %lu merged, %lu split, %lu converted for shaders, %lu cleared, %lu copied; by the DMA: %lu merged, %lu copied, %lu red <-> blue, %lu filled, %lu split; %lu of the merged and split ones at the addresses that it likes\n", nby[MERGED] / 1000, nby[SPLIT] / 1000, ntexel / 1000, nby[CLEARED] / 1000, nby[MOVED] / 1000, nby[D_MERGED] / 1000, nby[D_COPIED] / 1000, nby[D_SWAPPED] / 1000, nby[D_FILLED] / 1000, nby[D_SPLIT] / 1000, nby[D_ROUND] / 1000);
}
static void idle(void) { unsigned long n = sent; if (fin < n) { ws->finish(ws); if (fin < n) fin = n; } }
void tg_pipe_wait(struct softpipe_context *sp, struct softpipe_resource *r)
{
   if (mode < 1 || !r->dt || !ws->import) return;
   if (r->tg_shared && r->tg_shared != &none) { if (sp->tg && fin < sent) sp->tg->nwait++; idle(); return; }
   struct sw_winsys *sw = softpipe_screen(sp->pipe.screen)->winsys; struct winsys_handle wh = { .type = WINSYS_HANDLE_TYPE_FD }; if (!sw->displaytarget_get_handle(sw, r->dt, &wh)) return;       /* another program's: the buffer knows who draws in it */
   for (unsigned k = 0; k < 2; k++) { struct dma_buf_sync y = { .flags = DMA_BUF_SYNC_READ | (k ? DMA_BUF_SYNC_END : DMA_BUF_SYNC_START) }; while (ioctl(wh.handle, DMA_BUF_IOCTL_SYNC, &y) && (errno == EINTR || errno == EAGAIN)) ; }
   close(wh.handle);
}
static void attach(struct softpipe_context *sp, struct tg_pipe *t) { if (t->detached) sp_tile_cache_set_surface(sp->cbuf_cache[0], &sp->framebuffer.cbufs[0]); t->detached = false; }
static void rewind_(struct tg_pipe *t) { t->used = 0; for (int k = 0; k < 4; k++) pipe_resource_reference(&t->there[k].r, NULL); memset(t->there, 0, sizeof t->there); memset(t->con, 0, sizeof t->con); }
static void done(struct tg_pipe *t)                       /* nothing waits any more */
{
   while (t->nchunk > 1) { ws->destroy(ws, t->chunk[--t->nchunk]); FREE(t->chunk[t->nchunk]); } rewind_(t);
   if (!t->pending) return;
   t->pending = false; pthread_mutex_lock(&mx);
   if (!--waiting) ended[round_now++ % ARRAY_SIZE(ended)] = sent;
   if (!waiting) for (struct tg_tex *q; (q = junk);) { junk = q->next; gone(q); }
   pthread_mutex_unlock(&mx);
}
void tg_pipe_drop_tex(struct tg_tex *x)
{
   for (struct tg_tex *n; x; x = n) { n = x->next; pthread_mutex_lock(&mx); if (waiting) x->next = junk, junk = x; else gone(x); pthread_mutex_unlock(&mx); }
}

void tg_pipe_drop_shared(struct tg_shared *b)
{
   if (!b || b == &none) return;
   pthread_mutex_lock(&mx);
   if (!--b->refs) { struct tg_shared **p = &shared; while (*p != b) p = &(*p)->next; *p = b->next; ws->destroy(ws, &b->b); FREE(b); }
   pthread_mutex_unlock(&mx);
}
/* may the GPU draw into this picture itself? RGB565, 2048 bytes a row, all its tiles in the buffer */
static struct tg_shared *straight(struct softpipe_context *sp, const struct pipe_surface *s)
{
   struct softpipe_resource *r = softpipe_resource(s->texture); unsigned w = pipe_surface_width(s), h = pipe_surface_height(s); struct tg_shared *b = r->tg_shared;
   if (whole || !ws->import || !r->dt || s->format != PIPE_FORMAT_B5G6R5_UNORM || s->level || s->first_layer || w > FW || h > FH || b == &none) return NULL;
   if (b) return b;
   struct sw_winsys *sw = softpipe_screen(sp->pipe.screen)->winsys; struct winsys_handle wh = { .type = WINSYS_HANDLE_TYPE_FD }; struct tg_bo o = { 0 };
   r->tg_shared = &none; if (!sw->displaytarget_get_handle(sw, r->dt, &wh)) return NULL;
   pthread_mutex_lock(&mx);
   if (!ws->import(ws, wh.handle, &o)) {
      for (b = shared; b && b->b.handle != o.handle; b = b->next) ;
      if (b) b->refs++; else if ((b = CALLOC_STRUCT(tg_shared))) { b->b = o; b->refs = 1; b->next = shared; shared = b; } else ws->destroy(ws, &o);
   }
   pthread_mutex_unlock(&mx); close(wh.handle); if (!b) return NULL;
   if (wh.stride != 2048 || wh.offset || o.size < 2048 * (FH == 480 ? 480 : align(h, 32))) { tg_pipe_drop_shared(b); return NULL; }
   return r->tg_shared = b;
}

static bool eight(enum pipe_format f, uint8_t ch[4])        /* 8 bits a channel: which one each byte is */
{
   const struct util_format_description *d = util_format_description(f); if (d->layout != UTIL_FORMAT_LAYOUT_PLAIN || d->block.bits != 32 || d->nr_channels != 4 || d->colorspace != UTIL_FORMAT_COLORSPACE_RGB) return false;
   memset(ch, 4, 4);
   for (int j = 0; j < 4; j++) { if (d->channel[j].size != 8 || (d->channel[j].type != UTIL_FORMAT_TYPE_VOID && (d->channel[j].type != UTIL_FORMAT_TYPE_UNSIGNED || !d->channel[j].normalized))) return false; if (d->swizzle[j] < 4) ch[d->channel[d->swizzle[j]].shift / 8] = j; }
   return true;
}
/* what the draw calls touch in each part (b), and in all */
struct part { unsigned x, y, w, h; uint32_t at; };
static bool touched(const struct tg_pipe *t, const struct pipe_surface *s, struct part *b, struct pipe_box *all)
{
   unsigned w = pipe_surface_width(s), h = pipe_surface_height(s); unsigned X0 = w, Y0 = h, X1 = 0, Y1 = 0;
   for (int g = 0; g < t->cols * t->rows; g++) {
      unsigned x0 = g % t->cols * FW, y0 = g / t->cols * FH, pw = MIN2(w - x0, FW), ph = MIN2(h - y0, FH); const int *q = tg_stats(t->c[2 * g])->box; b[g].w = b[g].at = 0;
      if (!t->cleared) {
         if (!(t->drawn >> g & 1) || q[0] >= q[2] || q[1] >= q[3]) continue;
         int px = MIN2(q[2], (int)pw) - q[0], py = MIN2(q[3], (int)ph) - q[1]; if (px <= 0 || py <= 0) continue;
         x0 += q[0]; y0 += q[1]; pw = px; ph = py; b[g].at = 2048 * q[1] + 2 * q[0];
      }
      b[g].x = x0; b[g].y = y0; b[g].w = pw; b[g].h = ph; X0 = MIN2(X0, x0); Y0 = MIN2(Y0, y0); X1 = MAX2(X1, x0 + pw); Y1 = MAX2(Y1, y0 + ph);
   }
   if (X1 <= X0) return false;
   *all = (struct pipe_box){ .x = X0, .y = Y0, .z = s->first_layer, .width = X1 - X0, .height = Y1 - Y0, .depth = 1 }; return true;
}

/* The same with x from a multiple of 16 to one (or the edge): so the DMA moves whole lines. Only for frames that hold the picture there too: t->wide */
static void widen(const struct tg_pipe *t, const struct pipe_surface *s, struct part *b)
{
   for (int g = 0; g < t->cols * t->rows; g++) if (b[g].w) { unsigned u = b[g].x % 16, end = MIN2(pipe_surface_width(s), (g % t->cols + 1) * FW); b[g].x -= u; b[g].at -= 2 * u; b[g].w = MIN2(align(b[g].w + u, 16), end - b[g].x); }
}

/* ---- the DMA: some copies as one job. Not counted in `sent`: who sends it does that */
struct dma { u32 c[PARTS * 2 * TINYGPU_C_WORDS], h[4 * PARTS + 4], nc, nr, nb; struct drm_tinygpu_reloc rel[PARTS * 4]; };
static void dma_place(struct dma *d, u32 word, const struct tg_bo *b, u32 at)
{
   u32 k = 0; while (k < d->nb && d->h[k] != b->handle) k++;
   if (k == d->nb) d->h[d->nb++] = b->handle;
   d->rel[d->nr++] = (struct drm_tinygpu_reloc){ d->nc + word, TINYGPU_RELOC_CMDS, k, at, TINYGPU_RELOC_PLACE };
}
/* row: bytes written (SPLIT: read; b then is where the upper halves go, with the pitch of the lower ones); b with FILL: NULL, b_at the 32 bits */
static void dma_add(struct dma *d, u32 how, u32 row, u32 rows, const struct tg_bo *to, u32 to_at, u32 to_pitch, const struct tg_bo *a, u32 a_at, u32 a_pitch, const struct tg_bo *b, u32 b_at, u32 b_pitch)
{
   dma_place(d, TINYGPU_C_DST, to, to_at); if (a) dma_place(d, TINYGPU_C_SRC, a, a_at); if (b) dma_place(d, TINYGPU_C_SECOND, b, b_at);
   memcpy(d->c + d->nc, (const u32[TINYGPU_C_WORDS]){ TINYGPU_CMD_COPY | TINYGPU_C_WORDS << 16, how, 0, 0, b ? 0 : b_at, row, rows, to_pitch, a_pitch, b_pitch }, 4 * TINYGPU_C_WORDS); d->nc += TINYGPU_C_WORDS;
   nby[how == TINYGPU_COPY_SPLIT ? D_SPLIT : how == TINYGPU_COPY_MERGE ? D_MERGED : how == TINYGPU_COPY_FILL ? D_FILLED : how & TINYGPU_COPY_SWAP ? D_SWAPPED : D_COPIED] += (unsigned long)row / 4 * rows;
   if (how == TINYGPU_COPY_SPLIT ? a_pitch % 64 == 0 && (2 * to_at - a_at) % 64 == 0 : how == TINYGPU_COPY_MERGE && (to_pitch | to_at) % 32 == 0) nby[D_ROUND] += (unsigned long)row / 4 * rows;
}
static bool dma_go(struct dma *d) { return !d->nc || !ws->submit(ws, d->c, d->nc, d->rel, d->nr, d->h, d->nb); }
static bool unused(const struct tg_tex *x);

/* Where the rows of a picture begin: at multiples of so many bytes (0: it is none for the driver's memory: small, or of a format that the DMA is no use for).
 * The DMA is fastest if they begin at multiples of 64. But the texture unit knows no pitch: it reads only pictures in place whose rows lie close together. So those that it could read, r, g, b, a and seen by shaders, stay as
 * they are: a copy for each look at them costs more than the DMA loses (638 x 414 in the simulation: 4.0 ms; a split 0.8 and a merge at most 2.7 ms slower. Every OpenGL texture may be drawn into, so nobody says which ones will be). TINYGPU_PAD=1: all of them at 64, to compare. */
unsigned tg_pipe_pitch(const struct softpipe_resource *r)
{
   const struct pipe_resource *p = &r->base; uint8_t ch[4]; start();
   if (mode < 1 || !dma || (p->target != PIPE_TEXTURE_2D && p->target != PIPE_TEXTURE_RECT) || p->array_size > 1 || p->nr_samples > 1 || p->width0 * p->height0 < 4096 || p->width0 > 4096 || p->height0 > 4096 || !eight(p->format, ch)) return 0;
   return pad || !(p->bind & PIPE_BIND_SAMPLER_VIEW) || memcmp(ch, (const uint8_t[4]){ 0, 1, 2, 3 }, 4) ? 64 : 1;
}
/* A picture's memory. false: malloc, as ever */
bool tg_pipe_memory(struct softpipe_resource *r, unsigned long bytes)
{
   static unsigned ids; struct tg_mem *m; if (!tg_pipe_pitch(r)) return false;
   if (!(m = CALLOC_STRUCT(tg_mem)) || !(m->x = CALLOC_STRUCT(tg_tex)) || ws->create(ws, bytes, 0, &m->x->t.bo)) { if (m) FREE(m->x); FREE(m); return false; }
   if (mode == 1) memset(m->x->t.bo.map, 0, bytes);       /* (from the kernel it comes with zeros) */
   pthread_mutex_lock(&mx); m->id = ++ids; pthread_mutex_unlock(&mx); r->tg_mem = m; r->data = m->x->t.bo.map; return true;
}
bool tg_pipe_free(struct softpipe_resource *r)
{
   struct tg_mem *m = r->tg_mem; if (!m) return false;
   tg_pipe_drop_tex(m->x); tg_pipe_drop_tex(m->old); FREE(m); r->tg_mem = NULL; return true;
}
static bool busy(const struct tg_mem *m) { return m->read > fin || m->wrote > fin || !unused(m->x); }

/* before the CPU gets a pointer into it (softpipe has flushed already what was drawn into it) */
void tg_pipe_cpu(struct softpipe_context *sp, struct softpipe_resource *r, unsigned level, unsigned usage, const struct pipe_box *b)
{
   struct tg_mem *m = r->tg_mem; if (!m || usage & PIPE_MAP_UNSYNCHRONIZED) return;         /* (the tile caches: see tg_pipe_wait) */
   if (!(usage & PIPE_MAP_WRITE)) { if (m->wrote > fin) idle(); return; }
   bool draws = waiting && m->x->round == round_now; if (draws) tg_pipe_sync(sp);          /* draw calls that wait want it as it is */
   if (!busy(m)) return;
   if (!(usage & PIPE_MAP_READ) && !r->tg_maps && !r->base.last_level && (usage & PIPE_MAP_DISCARD_WHOLE_RESOURCE || (usage & PIPE_MAP_DISCARD_RANGE && b->width == r->base.width0 && b->height == r->base.height0)) && !(m->old && m->old_at > fin)) {      /* all of it is new: into another buffer */
      struct tg_tex *n = m->old; if (!n && (n = CALLOC_STRUCT(tg_tex)) && ws->create(ws, m->x->t.bo.size, 0, &n->t.bo)) FREE(n), n = NULL;
      if (n) {
         struct tg_tex *was = m->x; tg_pipe_drop_tex(was->next); was->next = NULL; m->old = was; m->old_at = sent; if (waiting) tg_pipe_drop_tex(was), m->old = NULL;
         m->x = n; n->round = 0; m->wrote = m->read = 0; r->data = n->t.bo.map; return;
      }
   }
   struct timespec a, z; clock_gettime(CLOCK_MONOTONIC, &a); idle(); clock_gettime(CLOCK_MONOTONIC, &z);
   if (draws || (z.tv_sec - a.tv_sec) * 1000000000ll + z.tv_nsec - a.tv_nsec > 1000000) m->apart = true;
}
/* before the CPU draws or reckons with pictures that nobody maps for it */
void tg_pipe_cpu_all(struct softpipe_context *sp) { tg_pipe_sync(sp); if (mode > 0 && dma) idle(); }

/* a picture is to be cleared now, as the tile cache was told before (pixel: all of it, to this; NULL: some tiles). false: by the CPU, which may */
bool tg_pipe_clears(struct softpipe_context *sp, struct pipe_transfer *x, const uint32_t *pixel)
{
   struct softpipe_resource *r = softpipe_resource(x->resource); struct tg_mem *m = r->tg_mem; if (!m) return false;
   if (pixel && x->box.width * x->box.height >= 4096 && !(waiting && m->x->round == round_now)) {
      struct dma d = { .nc = 0 }; dma_add(&d, TINYGPU_COPY_FILL, 4 * x->box.width, x->box.height, &m->x->t.bo, r->level_offset[x->level], r->stride[x->level], NULL, 0, 0, NULL, *pixel, 0);
      if (dma_go(&d)) { m->wrote = ++sent; tg_pipe_wrote(r, x->level, &x->box); return true; }
   }
   if (busy(m)) idle();
   nby[CLEARED] += x->box.width * x->box.height; return false;
}

/* one picture's box into another one. false: by the CPU */
bool tg_pipe_copy(struct softpipe_context *sp, struct pipe_resource *dst, unsigned dl, unsigned dx, unsigned dy, unsigned dz, struct pipe_resource *src, unsigned sl, const struct pipe_box *b)
{
   struct softpipe_resource *to = softpipe_resource(dst), *from = softpipe_resource(src); struct tg_mem *m = to->tg_mem, *n = from->tg_mem; if (mode < 1 || dst->target == PIPE_BUFFER) return false;
   if (m && n && !dz && !b->z && b->depth == 1 && b->width > 0 && b->height > 0 && (m != n || dl != sl) && (b->width * b->height >= 4096 || busy(m) || busy(n))) {
      softpipe_flush_resource(&sp->pipe, src, sl, 0, 0, true, true, false); softpipe_flush_resource(&sp->pipe, dst, dl, 0, 0, false, true, false); if (waiting && m->x->round == round_now) tg_pipe_sync(sp);
      struct dma d = { .nc = 0 }; dma_add(&d, TINYGPU_COPY_COPY, 4 * b->width, b->height, &m->x->t.bo, to->level_offset[dl] + dy * to->stride[dl] + 4 * dx, to->stride[dl], &n->x->t.bo, from->level_offset[sl] + b->y * from->stride[sl] + 4 * b->x, from->stride[sl], NULL, 0, 0);
      if (dma_go(&d)) { m->wrote = n->read = ++sent; tg_pipe_wrote(to, dl, &(struct pipe_box){ .x = dx, .y = dy, .width = b->width, .height = b->height, .depth = 1 }); return true; }
   }
   nby[MOVED] += b->width * b->height; return false;
}

/* the two halves that were drawn, into the picture. false: not done */
static bool merge(struct tg_pipe *t, const struct pipe_surface *s)
{
   struct softpipe_resource *r = softpipe_resource(s->texture); struct tg_mem *m = r->tg_mem; struct part b[PARTS]; struct pipe_box all; struct dma d; const unsigned l = s->level, p = r->stride[l]; d.nc = d.nr = d.nb = 0;
   if (!m || t->n != 2 || s->first_layer) return false;
   if (!touched(t, s, b, &all)) return true;
   if (t->wide && p % 64 == 0) widen(t, s, b);             /* (beside what was drawn the frames have what is there already) */
   for (int g = 0; g < t->cols * t->rows; g++) if (b[g].w) dma_add(&d, TINYGPU_COPY_MERGE, 4 * b[g].w, b[g].h, &m->x->t.bo, r->level_offset[l] + b[g].y * p + 4 * b[g].x, p, &t->frame[2 * g], b[g].at, 2048, &t->frame[2 * g + 1], b[g].at, 2048);
   if (!dma_go(&d)) return false;
   m->wrote = sent + 1; m->apart = false; tg_pipe_wrote(r, l, &all); return true;
}

/* the picture into the two frames, which are two buffers, so they never overlap. false: not done. (All is in the order of the queue: what was drawn before is there, and what comes now finds the halves) */
static bool split(struct tg_pipe *t, const struct pipe_surface *s)
{
   struct softpipe_resource *r = softpipe_resource(s->texture); struct tg_mem *m = r->tg_mem; struct part b[PARTS]; struct pipe_box all; struct dma d; const unsigned l = s->level, p = r->stride[l]; d.nc = d.nr = d.nb = 0;
   if (!half || !m || t->n != 2 || s->first_layer) return false;
   if (!touched(t, s, b, &all)) return true;
   if (all.width * all.height < 2048 && fin >= sent) return false;         /* (nothing to wait for: the CPU is faster than a job) */
   if (p % 64 == 0) widen(t, s, b);                        /* (the frames still have another picture, all of which is where it belongs: nothing is lost) */
   for (int g = 0; g < t->cols * t->rows; g++) if (b[g].w) dma_add(&d, TINYGPU_COPY_SPLIT, 4 * b[g].w, b[g].h, &t->frame[2 * g], b[g].at, 2048, &m->x->t.bo, r->level_offset[l] + b[g].y * p + 4 * b[g].x, p, &t->frame[2 * g + 1], b[g].at, 0);
   if (!dma_go(&d)) return false;
   m->read = ++sent; t->wide = p % 64 == 0; return true;
}

/* the picture into the frames, or back: only what the draw calls touch */
static bool copy(struct softpipe_context *sp, struct tg_pipe *t, const struct pipe_surface *s, bool back)
{
   struct part b[PARTS]; struct pipe_box all; struct pipe_transfer *x; if (!touched(t, s, b, &all)) return true;
   if (dma) idle();                                       /* (the DMA may still read the frames for the picture before, or write this one) */
   const unsigned X0 = all.x, Y0 = all.y; uint8_t *m = sp->pipe.texture_map(&sp->pipe, s->texture, s->level, (back ? PIPE_MAP_WRITE : PIPE_MAP_READ) | PIPE_MAP_UNSYNCHRONIZED, &all, &x); if (!m) return false;
   for (int g = 0; g < t->cols * t->rows; g++) {
      unsigned pw = b[g].w, ph = b[g].h, x0 = b[g].x - X0, y0 = b[g].y - Y0; if (!pw) continue;
      nby[back ? MERGED : SPLIT] += pw * ph;
      uint8_t *f = (uint8_t *)t->frame[2 * g].map + b[g].at;
      if (t->n == 1) {
         if (back) util_format_translate(s->format, m, x->stride, x0, y0, PIPE_FORMAT_B5G6R5_UNORM, f, 2048, 0, 0, pw, ph); else util_format_translate(PIPE_FORMAT_B5G6R5_UNORM, f, 2048, 0, 0, s->format, m, x->stride, x0, y0, pw, ph);
      } else for (unsigned y = 0; y < ph; y++) {      /* two pixels at a time: words, not half words */
         uint32_t *p = (uint32_t *)(m + (size_t)(y0 + y) * x->stride) + x0; uint16_t *a = (uint16_t *)f + 1024 * y, *c = (uint16_t *)((uint8_t *)t->frame[2 * g + 1].map + b[g].at) + 1024 * y; unsigned k = 0;
         if ((uintptr_t)a & 2) { if (back) p[0] = a[0] | (uint32_t)c[0] << 16; else a[0] = p[0], c[0] = p[0] >> 16; k = 1; }
         if (back) for (; k + 2 <= pw; k += 2) { uint32_t l = *(uint32_t *)(a + k), u = *(uint32_t *)(c + k); p[k] = (l & 0xffff) | u << 16; p[k + 1] = l >> 16 | (u & 0xffff0000); }
         else for (; k + 2 <= pw; k += 2) { uint32_t l = p[k], u = p[k + 1]; *(uint32_t *)(a + k) = (l & 0xffff) | u << 16; *(uint32_t *)(c + k) = l >> 16 | (u & 0xffff0000); }
         if (k < pw) { if (back) p[k] = a[k] | (uint32_t)c[k] << 16; else a[k] = p[k], c[k] = p[k] >> 16; }
      }
   }
   sp->pipe.texture_unmap(&sp->pipe, x); return true;
}

static unsigned id_of(struct pipe_resource *r) { struct tg_mem *m = softpipe_resource(r)->tg_mem; return m ? m->id : 0; }
void tg_pipe_sync(struct softpipe_context *sp)
{
   struct tg_pipe *t = sp->tg; struct pipe_surface *s = &sp->framebuffer.cbufs[0]; int r = 0;

   if (!t || !t->pending) return;
   if (t->flat) {
      if ((r = tg_2d_flush(t->two, &t->flat->b, pipe_surface_width(s), pipe_surface_height(s)))) fprintf(stderr, "tinygpu: a frame was not drawn: %d\n", r);
      const struct tg_2d_stats *q = tg_2d_stats(t->two); sent++; t->nsync++; t->npass += q->passes; t->ntile += q->tiles; t->ntri += 2 * q->rects;
      if (debug > 1) fprintf(stderr, "tinygpu: frame %lu: %p %u x %u direct, %u rectangles, %u passes\n", t->nsync, (void *)s->texture, pipe_surface_width(s), pipe_surface_height(s), t->nflat, q->passes);
      t->flat = NULL; done(t); tg_pipe_wrote(softpipe_resource(s->texture), s->level, NULL); t->cleared = t->load = t->place = t->direct = false; attach(sp, t); t->held = NULL; return;
   }
   if (t->cleared && !t->direct && dma) {                   /* the parts without a draw call */
      struct dma d; d.nc = d.nr = d.nb = 0;
      EACH(t, j) if (!(t->drawn >> j / 2 & 1)) dma_add(&d, TINYGPU_COPY_FILL, 2048, t->frame[j].size / 2048, &t->frame[j], 0, 2048, NULL, 0, 0, NULL, t->fill[j % 2] * 0x10001u, 0);
      if (dma_go(&d)) t->drawn = ~0ull; else idle();
   }
   if (t->cleared && !t->direct) EACH(t, j) if (!(t->drawn >> j / 2 & 1)) { uint16_t *q = t->frame[j].map; for (u32 k = 0; k < t->frame[j].size / 2; k++) q[k] = t->fill[j % 2]; }
   if (t->cleared && FW != 640 && !whole) EACH(t, j) tg_part(t->c[j], t->place ? 1 : 2);      /* (the first pass writes all of it, the others what they touch) */
   bool all = t->cleared, load = t->load; unsigned long before = sent;
   if (!t->cleared) {
      EACH(t, j) if (t->drawn >> j / 2 & 1) { tg_part(t->c[j], FW == 640 || whole ? 0 : t->place ? 1 : 2); int e = tg_prepare(t->c[j]); r = r ? r : e; }
      before = sent; t->wide = !load; if (load && !split(t, s) && !copy(sp, t, s, false)) r = r ? r : -1;
      all = t->cols * t->rows == 1 && ({ const int *q = tg_stats(t->c[0])->box; q[0] <= 0 && q[1] <= 0 && q[2] >= (int)pipe_surface_width(s) && q[3] >= (int)pipe_surface_height(s); });
   }
   EACH(t, j) { int e = tg_flush(t->c[j]); r = r ? r : e; t->ntile += tg_stats(t->c[j])->tiles; t->nall += tg_stats(t->c[j])->passes * DIV_ROUND_UP(MIN2(pipe_surface_width(s), FW), 64) * DIV_ROUND_UP(MIN2(pipe_surface_height(s), FH), 32); } if (tg_stats(t->c[0])->launches || tg_stats(t->c[0])->passes) fin = MAX2(fin, before);      /* (the vertices were waited for, so all before them is done; perhaps not the split, which comes after them) */
   const bool merged = !t->direct && !r && merge(t, s);
   if ((t->direct || merged) && !whole) {
      sent++; struct tg_bo *q = t->nchunk ? t->chunk[0] : NULL;                              /* the next draw calls write elsewhere */
      if (q) { if (t->spare && t->spare_at > fin) idle(); if (t->spare) t->chunk[0] = t->spare; else { t->chunk[0] = t->chunk[t->nchunk - 1]; t->nchunk--; } t->spare = q; t->spare_at = sent; }
   } else { ws->finish(ws); fin = MAX2(fin, sent); }
   if (r) fprintf(stderr, "tinygpu: a frame was not drawn: %d\n", r);
   if (debug > 1) EACH(t, j) { const struct tg_stats *q = tg_stats(t->c[j]); if (j % 2 == 0) fprintf(stderr, "tinygpu: frame %lu: %p %u x %u%s: %d,%d - %d,%d, %u passes, %u draws\n", t->nsync, (void *)s->texture, pipe_surface_width(s), pipe_surface_height(s), t->direct ? " direct" : "", q->box[0], q->box[1], q->box[2], q->box[3], q->passes, q->draws); }
   EACH(t, j) { if (j % 2 == 0) t->ntri += tg_stats(t->c[j])->triangles; t->npass += tg_stats(t->c[j])->passes; } t->nsync++; if (t->zgpu) t->zclean = false; done(t); bool direct = t->direct;
   if (debug && t->nsync % 16 == 0) fprintf(stderr, "tinygpu: %p: %lu frames, %lu passes, %lu of %lu tiles, waited for the queue %lu times, %lu texels converted\n", (void *)t, t->nsync, t->npass, t->ntile, t->nall, t->nwait, ntexel);
   if (direct) tg_pipe_wrote(softpipe_resource(s->texture), s->level, NULL); else if (!merged) copy(sp, t, s, true);
   t->cleared = t->load = t->place = t->direct = false; attach(sp, t); t->held = direct || (load && !all) ? NULL : s->texture; t->held_format = s->format; t->held_stamp = softpipe_resource(s->texture)->timestamp; t->held_level = s->level; t->held_layer = s->first_layer; t->held_id = id_of(s->texture);
}

void tg_pipe_before_clear(struct softpipe_context *sp, unsigned buffers, bool part)
{
   struct tg_pipe *t = sp->tg; if (!t) return;
   if (sp->framebuffer.cbufs[0].texture) { struct softpipe_resource *q = softpipe_resource(sp->framebuffer.cbufs[0].texture); if (q->tg_shared) idle(); }      /* (the CPU writes the clear) */
   if (!t->pending) return;
   if (!part && (buffers & PIPE_CLEAR_COLOR0)) { if (t->flat) tg_2d_drop(t->two), t->flat = NULL; else EACH(t, j) tg_clear(t->c[j], 0, 0, 0); done(t); t->load = t->place = t->direct = false; attach(sp, t); if (t->zgpu) t->zclean = false; }       /* (nobody sees what was drawn) */
   else tg_pipe_sync(sp);
}
void tg_pipe_after_clear(struct softpipe_context *sp, unsigned buffers, bool part, const union pipe_color_union *color, double depth)
{
   struct tg_pipe *t = of(sp); if (!t) return;
   if (buffers & PIPE_CLEAR_COLOR0) { if (color || !t->held_id) t->held = NULL;         /* (only another picture: this one stays in the frames until something else is drawn) */
      t->cleared = !part; if (color) t->color = *color; if (sp->framebuffer.cbufs[0].texture) t->clear_stamp = softpipe_resource(sp->framebuffer.cbufs[0].texture)->timestamp; }
   if (buffers & PIPE_CLEAR_DEPTH) t->zclean = !part && depth == 1.0, t->zgpu = false;
}

static struct softpipe_resource *stencil_of(struct softpipe_context *sp)       /* a picture's depth and stencil, if there is one level and one layer */
{
   struct pipe_resource *r = sp->framebuffer.zsbuf.texture; return r && !r->last_level && r->array_size <= 1 && r->depth0 <= 1 && r->nr_samples <= 1 && r->target != PIPE_TEXTURE_CUBE ? softpipe_resource(r) : NULL;
}
bool tg_pipe_whole_clear(struct softpipe_context *sp, unsigned buffers, unsigned *stencil)
{
   struct softpipe_resource *r = of(sp) ? stencil_of(sp) : NULL; if (!r || buffers != PIPE_CLEAR_DEPTH || r->tg_stencil < 0) return false;
   *stencil = r->tg_stencil; return true;
}
void tg_pipe_stencil_is(struct softpipe_context *sp, unsigned stencil) { struct softpipe_resource *r = stencil_of(sp); if (r) r->tg_stencil = stencil & 255; }

struct nir_shader *tg_pipe_keep(const struct nir_shader *nir) { start(); return mode > 0 ? nir_shader_clone(NULL, nir) : NULL; }
struct nir_shader *tg_pipe_keep_tokens(const void *tokens, struct pipe_screen *screen) { return NULL; }       /* (when it is drawn with, in try(): a context makes 132 of them, and uses few) */
void tg_pipe_drop_shader(struct softpipe_context *sp, struct nir_shader *nir, struct tg_variant *v)
{
   if (v) tg_pipe_sync(sp);
   for (struct tg_variant *n; v; v = n) { n = v->next; if (v->plain) ralloc_free(v->plain); if (v->s) tg_shader_free(sp->tg->c[0], v->s); FREE(v); }
   ralloc_free(nir);
}
void tg_pipe_destroy(struct softpipe_context *sp)
{
   struct tg_pipe *t = sp->tg; if (!t) return;
   if (debug) {
      fprintf(stderr, "tinygpu: %lu draw calls by the GPU (%lu triangles, %lu frames, %lu passes, %lu of %lu tiles), %lu by the CPU\n", t->ndraw, t->ntri, t->nsync, t->npass, t->ntile, t->nall, t->ncpu);
      for (int k = 0; k < t->nwhy; k++) fprintf(stderr, "tinygpu:   %6lu %s\n", t->why[k].n, t->why[k].s);
   }
   if (t->two) tg_2d_destroy(t->two);
   t->flat = NULL;
   for (int j = 0; j < 2 * PARTS; j++) if (t->c[j]) tg_clear(t->c[j], 0, 0, 0);
   done(t); for (int j = 2 * PARTS; j--;) if (t->c[j]) { tg_destroy(t->c[j]); ws->destroy(ws, &t->frame[j]); } while (t->nchunk) { ws->destroy(ws, t->chunk[--t->nchunk]); FREE(t->chunk[t->nchunk]); } if (t->spare) { ws->destroy(ws, t->spare); FREE(t->spare); } FREE(t); sp->tg = NULL;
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

/* Compiled programs stay on disk, beside what Mesa keeps of the GLSL (softpipe_screen.disk_cache: its key has the build's number): a long one takes the 138K's CPU 10 s. Those that do not compile are kept as well, for these take longest */
struct kept { uint32_t bytes; int ni; char why[100]; uint8_t on[256]; uint32_t file[]; };
static bool kept_key(struct disk_cache *dc, struct tg_variant *v, const nir_shader *nir, cache_key key)
{
   extern char **environ; static const char *const other[] = { "DEBUG=", "COPY=", "PAD=", "WHOLE=", "DUMP=", "MORE=", "OLD_SIZE=" }; struct blob b; bool ok;      /* (those do not change the program; of MORE, tg_more is what does) */
   for (const struct tg_variant *o = v->next; o && !v->named; o = o->next) if (o->named) memcpy(v->name, o->name, sizeof v->name), v->named = true;
   if (!v->named) { blob_init(&b); nir_serialize(&b, nir, true); v->named = !b.out_of_memory; if (v->named) _mesa_blake3_compute(b.data, b.size, v->name); blob_finish(&b); if (!v->named) return false; }
   blob_init(&b); blob_write_string(&b, "tinygpu"); blob_write_bytes(&b, v->name, sizeof v->name); blob_write_bytes(&b, &v->key, sizeof v->key); blob_write_uint32(&b, tg_more);
   for (char **e = environ; e && *e; e++) if (!strncmp(*e, "TINYGPU_", 8)) { unsigned j = 0; while (j < ARRAY_SIZE(other) && strncmp(*e + 8, other[j], strlen(other[j]))) j++; if (j == ARRAY_SIZE(other)) blob_write_string(&b, *e); }
   ok = !b.out_of_memory; if (ok) disk_cache_compute_key(dc, b.data, b.size, key);
   blob_finish(&b); return ok;
}

static struct tg_variant *variant(struct softpipe_context *sp, struct tg_pipe *t, struct tg_variant **l, const nir_shader *nir, const struct tg_key *k)
{
   for (struct tg_variant *v = *l; v; v = v->next) if (!memcmp(&v->key, k, sizeof *k)) return v;
   struct tg_variant *v = CALLOC_STRUCT(tg_variant); struct disk_cache *dc = softpipe_screen(sp->pipe.screen)->disk_cache; const bool vs = nir->info.stage == MESA_SHADER_VERTEX; cache_key key; size_t n = 0; int ni = 0; struct kept *q = NULL; v->key = *k; v->next = *l; *l = v;
   if (dc && !kept_key(dc, v, nir, key)) dc = NULL;
   if (dc && (q = disk_cache_get(dc, key, &n)) && (n < sizeof *q || n - sizeof *q != q->bytes || memchr(q->why, 0, sizeof q->why) == NULL)) free(q), q = NULL;
   const bool had = q; if (q && q->bytes && !(v->s = tg_shader_load(t->c[0], q->file, q->bytes))) free(q), q = NULL;
   if (!q) {
      uint32_t *f = tg_compile(nir, k, &n, v->why, sizeof v->why, &ni); if (!f) n = 0;
      if (!(q = calloc(1, sizeof *q + n))) { free(f); strcpy(v->why, "no memory"); return v; }
      q->bytes = n; q->ni = f ? ni : 0; memcpy(q->why, v->why, sizeof q->why); if (f) memcpy(q->file, f, n); free(f); if (vs) tg_handed_on(nir, q->on);
      if (dc) { disk_cache_remove(dc, key); disk_cache_put(dc, key, q, sizeof *q + n, NULL); }      /* (a damaged file would stay for ever) */
      if (n) v->s = tg_shader_load(t->c[0], q->file, n);
   }
   memcpy(v->on, q->on, sizeof v->on); memcpy(v->why, q->why, sizeof v->why); if (q->bytes && !v->s) strcpy(v->why, "a shader that the driver does not load");
   if (debug > 1) fprintf(stderr, "tinygpu: %s shader%s: %d instructions %s%s\n", vs ? "vertex" : "pixel", k->blend ? " (blend)" : "", q->ni, v->why, had ? " (from the disk)" : "");
   free(q); return v;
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
/* .. and zeros behind them: the GPU starts vertices by the 32, and those too many read what comes there; a shader that takes it for a place in an array would read anywhere */
static void *vertices(struct tg_pipe *t, u32 n, u32 stride, const struct tg_bo **b, u32 *at) { char *d = space(t, n + 31 * stride, b, at); if (d) memset(d + n, 0, 31 * stride); return d; }

/* somebody wrote to this texture: into box b of this level, or (NULL) anywhere. The copies remember which boxes they do not have yet */
void tg_pipe_wrote(struct softpipe_resource *r, unsigned level, const struct pipe_box *b)
{
   unsigned was = r->timestamp++; if (r->base.target == PIPE_BUFFER) return;
   if (r->base.target != PIPE_TEXTURE_2D && r->base.target != PIPE_TEXTURE_RECT) b = NULL;
   int w = r->base.width0, h = r->base.height0; struct tg_box n = { .level = level }; if (b) n.x0 = b->x, n.y0 = b->y, n.x1 = b->x + b->width, n.y1 = b->y + b->height;
   if (b && (n.x1 <= n.x0 || n.y1 <= n.y0)) b = NULL;
   int *e = r->tg_ever; if (!b) e[0] = e[1] = 0, e[2] = w, e[3] = h; else if (!level) { bool none = e[2] <= e[0]; e[0] = none ? n.x0 : MIN2(e[0], n.x0); e[1] = none ? n.y0 : MIN2(e[1], n.y0); e[2] = MAX2(e[2], n.x1); e[3] = MAX2(e[3], n.y1); }
   for (struct tg_tex *x = r->tg; x; x = x->next) {
      if (x->stamp != was) x->all = true;
      x->stamp = r->timestamp; if (!b) x->all = true;
      if (x->all || level < x->first || level > x->last) continue;
      struct tg_box *to = NULL; int64_t least = INT64_MAX;                /* one that it touches; else a new one; else the one that grows least */
      for (int k = 0; k < x->nbox; k++) {
         struct tg_box *q = &x->box[k]; if (q->level != level) continue;
         if (n.x0 <= q->x1 && q->x0 <= n.x1 && n.y0 <= q->y1 && q->y0 <= n.y1) { to = q; break; }
         int64_t g = (int64_t)(MAX2(q->x1, n.x1) - MIN2(q->x0, n.x0)) * (MAX2(q->y1, n.y1) - MIN2(q->y0, n.y0)) - (int64_t)(q->x1 - q->x0) * (q->y1 - q->y0);
         if (x->nbox == ARRAY_SIZE(x->box) && g < least) least = g, to = q;
      }
      if (to) to->x0 = MIN2(to->x0, n.x0), to->y0 = MIN2(to->y0, n.y0), to->x1 = MAX2(to->x1, n.x1), to->y1 = MAX2(to->y1, n.y1);
      else if (x->nbox < ARRAY_SIZE(x->box)) x->box[x->nbox++] = n;
      else x->all = true;
   }
}

/* may the CPU write into this copy: has the GPU drawn all that was to read it? (mx is held) */
static bool unused(const struct tg_tex *x) { return !x->round || (x->round == round_now ? !waiting && fin >= ended[(round_now - 1) % ARRAY_SIZE(ended)] : fin >= ended[(round_now - x->round > ARRAY_SIZE(ended) ? round_now : x->round) % ARRAY_SIZE(ended)]); }

/* one byte or four bytes a texel, 8 bits a channel: straight to RGBA8 with the view's swizzle. false: another format */
static bool direct_4ub(enum pipe_format f, const uint8_t z[4], uint8_t *d, unsigned dr, const uint8_t *s, unsigned sr, int w, int h)
{
   const struct util_format_description *q = util_format_description(f); int from[4]; uint32_t one = 0, mul = 0, keep = 0, swap = 0, *o; bool easy = true;
   if (q->layout != UTIL_FORMAT_LAYOUT_PLAIN || q->colorspace != UTIL_FORMAT_COLORSPACE_RGB || !((q->block.bits == 8 && q->nr_channels == 1) || (q->block.bits == 32 && q->nr_channels == 4))) return false;
   for (unsigned j = 0; j < q->nr_channels; j++) if (q->channel[j].size != 8 || (q->channel[j].type != UTIL_FORMAT_TYPE_VOID && (q->channel[j].type != UTIL_FORMAT_TYPE_UNSIGNED || !q->channel[j].normalized))) return false;
   for (int j = 0; j < 4; j++) {
      int c = z[j] < 4 ? q->swizzle[z[j]] : z[j]; from[j] = c < 4 ? q->channel[c].shift : -1;
      if (c == PIPE_SWIZZLE_1) one |= 255u << 8 * j; else if (from[j] < 0) ; else { mul |= 1u << 8 * j; if (from[j] == 8 * j) keep |= 255u << 8 * j; else if (from[j] == (j == 0 ? 16 : j == 2 ? 0 : -1)) swap |= 255u << 8 * j; else easy = false; }
   }
   for (int y = 0; y < h; y++, d += dr, s += sr) {
      const uint32_t *i = (const uint32_t *)s; o = (uint32_t *)d;
      if (q->block.bits == 8) for (int k = 0; k < w; k++) o[k] = s[k] * mul | one;
      else if (keep == ~0u) memcpy(o, i, 4 * w);
      else if (easy) for (int k = 0; k < w; k++) { uint32_t v = i[k]; o[k] = (v & keep) | ((v >> 16 | v << 16) & swap) | one; }
      else for (int k = 0; k < w; k++) { uint32_t v = i[k], n = one; for (int j = 0; j < 4; j++) if (from[j] >= 0) n |= (v >> from[j] & 255) << 8 * j; o[k] = n; }
   }
   return true;
}

/* a view of a picture in the driver's memory: the bytes as the shader is to see them: 0: r, g, b, a; +1: red and blue change places; +2: alpha is 1; -1: otherwise */
static int order(const struct pipe_sampler_view *v)
{
   const struct util_format_description *q = util_format_description(v->format); const uint8_t z[4] = { v->swizzle_r, v->swizzle_g, v->swizzle_b, v->swizzle_a }; uint8_t ch[4]; int at[4]; if (!eight(v->format, ch) || v->u.tex.first_layer) return -1;
   for (int j = 0; j < 4; j++) { int c = z[j] < 4 ? q->swizzle[z[j]] : z[j]; at[j] = c < 4 ? q->channel[c].shift : c == PIPE_SWIZZLE_1 ? -1 : -2; }
   if (at[1] != 8 || (at[3] != 24 && at[3] != -1) || !((at[0] == 0 && at[2] == 16) || (at[0] == 16 && at[2] == 0))) return -1;
   return (at[0] == 16) + 2 * (at[3] == -1);
}
/* .. itself as a texture. how: the caller can do with another order and pitch (only tg_2d can): [0] order, [1] bytes a row */
static const struct tg_texture *in_place(struct softpipe_context *sp, struct pipe_sampler_view *v, unsigned first, unsigned last, int *how)
{
   struct softpipe_resource *r = softpipe_resource(v->texture); struct tg_mem *m = r->tg_mem; const int o = order(v); struct tg_tex *x; if (m->apart || o < 0 || (o && !how)) return NULL;
   for (unsigned l = first; l <= last && !how; l++) if (r->stride[l] != 4 * u_minify(r->base.width0, l)) return NULL;
   if (sp->dirty_render_cache && (v->texture == sp->framebuffer.zsbuf.texture || ({ bool f = false; for (unsigned k = 0; k < sp->framebuffer.nr_cbufs; k++) f |= v->texture == sp->framebuffer.cbufs[k].texture; f; }))) softpipe_flush_resource(&sp->pipe, v->texture, first, 0, 0, true, true, false);
   for (x = m->x->next; x && (x->first != first || x->last != last); x = x->next) ;
   if (!x) {
      if (!(x = CALLOC_STRUCT(tg_tex))) return NULL;
      x->alias = true; x->first = first; x->last = last; x->t.bo = m->x->t.bo; x->t.w = u_minify(r->base.width0, first); x->t.h = u_minify(r->base.height0, first); x->t.levels = last - first + 1; for (unsigned l = first; l <= last; l++) x->t.at[l - first] = r->level_offset[l];
      x->next = m->x->next; m->x->next = x;
   }
   if (how) how[0] = o, how[1] = r->stride[first];
   x->round = m->x->round = round_now; return &x->t;
}

static bool fill(struct softpipe_context *sp, struct pipe_sampler_view *v, struct tg_tex *x, struct tg_box b)
{
   struct softpipe_resource *r = softpipe_resource(v->texture); int w = u_minify(r->base.width0, b.level), h = u_minify(r->base.height0, b.level), bw = util_format_get_blockwidth(v->format), bh = util_format_get_blockheight(v->format); struct pipe_transfer *q;
   b.x0 -= b.x0 % bw; b.y0 -= b.y0 % bh; b.x1 = MIN2(align(b.x1, bw), w); b.y1 = MIN2(align(b.y1, bh), h); if (b.x1 <= b.x0 || b.y1 <= b.y0) return true;
   struct tg_mem *mem = r->tg_mem; int o = mem ? order(v) : -1;
   if ((o == 0 || o == 1) && ((b.x1 - b.x0) * (b.y1 - b.y0) >= 8192 || mem->wrote > fin || x->filled > fin)) {      /* (for a small box a job costs more than the CPU's loop) */
      softpipe_flush_resource(&sp->pipe, v->texture, b.level, 0, 0, true, true, false); struct dma c; c.nc = c.nr = c.nb = 0;
      dma_add(&c, TINYGPU_COPY_COPY | (o ? TINYGPU_COPY_SWAP : 0), 4 * (b.x1 - b.x0), b.y1 - b.y0, &x->t.bo, x->t.at[b.level - x->first] + 4 * (w * b.y0 + b.x0), 4 * w, &mem->x->t.bo, r->level_offset[b.level] + b.y0 * r->stride[b.level] + 4 * b.x0, r->stride[b.level], NULL, 0, 0);
      if (dma_go(&c)) { mem->read = x->filled = ++sent; return true; }
   }
   if (x->filled > fin) idle();                            /* (a box beside this one may be on its way: in the cache lines that both have a part of, the CPU would bring back what was there before) */
   uint8_t *d = (uint8_t *)x->t.bo.map + x->t.at[b.level - x->first] + 4 * ((size_t)w * b.y0 + b.x0); const uint8_t *z = x->swz;
   const void *m = sp->pipe.texture_map(&sp->pipe, v->texture, b.level, PIPE_MAP_READ, &(struct pipe_box){ .x = b.x0, .y = b.y0, .z = v->u.tex.first_layer, .width = b.x1 - b.x0, .height = b.y1 - b.y0, .depth = 1 }, &q); if (!m) return false;
   ntexel += (unsigned long)(b.x1 - b.x0) * (b.y1 - b.y0); bool did = direct_4ub(v->format, z, d, 4 * w, m, q->stride, b.x1 - b.x0, b.y1 - b.y0);
   if (!did) util_format_read_4ub(v->format, d, 4 * w, m, q->stride, 0, 0, b.x1 - b.x0, b.y1 - b.y0);
   sp->pipe.texture_unmap(&sp->pipe, q); if (did) return true;
   if (z[0] != 0 || z[1] != 1 || z[2] != 2 || z[3] != 3) for (int y = b.y0; y < b.y1; y++, d += 4 * w) for (int k = 0; k < b.x1 - b.x0; k++) { uint8_t *c = d + 4 * k, p[6] = { c[0], c[1], c[2], c[3], 0, 255 }; for (int j = 0; j < 4; j++) c[j] = p[z[j] < 6 ? z[j] : 4]; }
   return true;
}

/* a texture as the shaders want it: RGBA8, its levels one behind the other. What somebody wrote since then is converted again, no more. The GPU may still be reading the copy: then another one takes its turn (they stay, two or three of them) */
static const struct tg_texture *texture(struct softpipe_context *sp, struct pipe_sampler_view *v, bool mip, int *how)
{
   struct softpipe_resource *r = softpipe_resource(v->texture); uint8_t z[4] = { v->swizzle_r, v->swizzle_g, v->swizzle_b, v->swizzle_a }; unsigned first = v->u.tex.first_level, last = mip ? MIN2(v->u.tex.last_level, first + 11) : first; struct tg_tex *x = NULL, *old = NULL; u32 at = 0; int n = 0;
   if (how) how[0] = 0, how[1] = 4 * u_minify(r->base.width0, first);
   if (r->tg_mem) { const struct tg_texture *q = in_place(sp, v, first, last, how); if (q) return q; }
#define SAME(q) ((q)->format == v->format && !memcmp((q)->swz, z, 4) && (q)->first == first && (q)->last == last && (q)->layer == v->u.tex.first_layer)
   pthread_mutex_lock(&mx);
   for (struct tg_tex *q = r->tg; q; q = q->next) if (SAME(q)) {
      n++; if (q->stamp == r->timestamp && !q->all && !q->nbox) { x = q; break; }
      if (unused(q) && (!x || (x->all && !q->all))) x = q;
      if (!old || round_now - q->round > round_now - old->round) old = q;
   }
   pthread_mutex_unlock(&mx);
   if (x && x->stamp == r->timestamp && !x->all && !x->nbox) {
      x->round = round_now;
      for (struct tg_tex **p = &r->tg, *q; (q = *p);) if (q != x && SAME(q) && round_now - q->round > 200) { *p = q->next; q->next = NULL; tg_pipe_drop_tex(q); } else p = &q->next;       /* (it does not change any more: one is enough) */
      return &x->t;
   }
   if (!x && old && n >= (old->t.bo.size >= 1 << 18 ? 2 : 3)) {
      if (old->round != round_now || !waiting) { idle(); x = old; }                   /* sent: it is done soon */
      else { struct tg_tex **p = &r->tg; while (*p != old) p = &(*p)->next; *p = old->next; old->next = NULL; tg_pipe_drop_tex(old); old = NULL; }      /* draw calls that wait want all of them: this one goes when they are done */
   }
   if (!x) {
      if (!(x = CALLOC_STRUCT(tg_tex))) return NULL;
      x->format = v->format; memcpy(x->swz, z, 4); x->first = first; x->last = last; x->layer = v->u.tex.first_layer; x->t.w = u_minify(r->base.width0, first); x->t.h = u_minify(r->base.height0, first); x->t.levels = last - first + 1; x->all = true; x->stamp = r->timestamp;
      for (unsigned l = first; l <= last; l++) x->t.at[l - first] = at, at = align(at + 4 * u_minify(r->base.width0, l) * u_minify(r->base.height0, l), 32);
      if (ws->create(ws, at, 0, &x->t.bo)) {
         FREE(x); x = NULL; if (old && (old->round != round_now || !waiting)) idle(), x = old; if (!x) return NULL;
      } else {
         const int *e = r->tg_ever; x->next = r->tg; r->tg = x;
         if (!r->dt && !r->base.last_level && r->base.array_size <= 1 && (r->base.target == PIPE_TEXTURE_2D || r->base.target == PIPE_TEXTURE_RECT) && (int64_t)(e[2] - e[0]) * (e[3] - e[1]) < (int64_t)r->base.width0 * r->base.height0 / 2) {      /* most of it was never written: nothing is there */
            memset(x->t.bo.map, 0, at); x->all = false; if (e[2] > e[0]) x->box[x->nbox++] = (struct tg_box){ 0, e[0], e[1], e[2], e[3] };
         }
      }
   }
   if (x->stamp != r->timestamp) x->all = true;
   for (int k = 0; x->all || x->nbox || !k; k++) {                        /* (to look at the texture may bring what was drawn into it: then once more) */
      struct tg_box b[ARRAY_SIZE(x->box)]; int nb = x->nbox; bool all = x->all; memcpy(b, x->box, sizeof b); x->nbox = 0; x->all = false; x->stamp = r->timestamp;
      if (all) { for (unsigned l = first; l <= last; l++) if (!fill(sp, v, x, (struct tg_box){ l, 0, 0, u_minify(r->base.width0, l), u_minify(r->base.height0, l) })) { x->all = true; return NULL; } }
      else for (int i = 0; i < nb; i++) if (!fill(sp, v, x, b[i])) { x->all = true; return NULL; }
   }
   x->round = round_now; return &x->t;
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

/* ---- upright rectangles that are one colour or a picture texel on pixel: what a browser's or a desktop's compositor draws. Its shaders are long sums of products that come to nothing; here the CPU works them
 * out once (4 corners), and tg_2d draws all such rectangles of a picture as one job with a program of a tenth of the length, no vertices for the GPU and one texel read for each pixel, not four */
struct lin { float c[5]; };                               /* a number of the shader: so much of the texel's r, g, b, a, and so much besides */
enum { LINS = 256 };
struct flat_tex { int unit, loc[2], comp[2]; };
static bool not_flat(int line) { if (debug > 3) fprintf(stderr, "tinygpu: not a plain rectangle: line %d\n", line); return false; }
static bool lin_run(const nir_shader *s, struct softpipe_context *sp, const float in[16][4], struct lin (*v)[4], struct lin out[64][4], uint64_t *wrote, struct flat_tex *x)
{
   const nir_function_impl *f = nir_shader_get_entrypoint((nir_shader *)s); const int st = s->info.stage; if (!f || f->ssa_alloc > LINS || !exec_list_is_singular(&f->body)) return not_flat(__LINE__);
#define SRC(j, k) v[a->src[j].src.ssa->index][a->src[j].swizzle[k]]
   nir_foreach_block(b, (nir_function_impl *)f) nir_foreach_instr(p, b) switch (p->type) {
   case nir_instr_type_load_const: { const nir_load_const_instr *q = nir_instr_as_load_const(p); if (q->def.bit_size != 32 || q->def.num_components > 4) return not_flat(__LINE__); for (int k = 0; k < q->def.num_components; k++) v[q->def.index][k] = (struct lin){ .c[4] = q->value[k].f32 }; break; }
   case nir_instr_type_alu: {
      const nir_alu_instr *a = nir_instr_as_alu(p); const int n = a->def.num_components; struct lin r[4] = { 0 }; if (a->def.bit_size != 32 || n > 4) return not_flat(__LINE__);
      if (a->op == nir_op_vec2 || a->op == nir_op_vec3 || a->op == nir_op_vec4) for (int k = 0; k < n; k++) r[k] = SRC(k, 0);
      else for (int k = 0; k < n; k++) {
         const struct lin d = SRC(0, k); float m;
         if (a->op == nir_op_mov) r[k] = d;
         else if (a->op == nir_op_fneg) for (int i = 0; i < 5; i++) r[k].c[i] = -d.c[i];
         else if (a->op == nir_op_fadd || a->op == nir_op_fsub) for (int i = 0; i < 5; i++) m = SRC(1, k).c[i], r[k].c[i] = a->op == nir_op_fadd ? d.c[i] + m : d.c[i] - m;
         else if (a->op == nir_op_fmul || a->op == nir_op_ffma) {
            const struct lin e = SRC(1, k); bool dn = d.c[0] == 0 && d.c[1] == 0 && d.c[2] == 0 && d.c[3] == 0, en = e.c[0] == 0 && e.c[1] == 0 && e.c[2] == 0 && e.c[3] == 0; if (!dn && !en) return not_flat(__LINE__);
            for (int i = 0; i < 5; i++) r[k].c[i] = (dn ? e.c[i] * d.c[4] : d.c[i] * e.c[4]) + (a->op == nir_op_ffma ? SRC(2, k).c[i] : 0);
         } else return not_flat(__LINE__);
      }
      memcpy(v[a->def.index], r, sizeof r); break; }
   case nir_instr_type_intrinsic: {
      const nir_intrinsic_instr *i = nir_instr_as_intrinsic(p); const int n = i->num_components ? i->num_components : 1;
      if (i->intrinsic == nir_intrinsic_load_barycentric_pixel) break;
      if (i->intrinsic == nir_intrinsic_load_ubo) {
         if (!nir_src_is_const(i->src[0]) || !nir_src_is_const(i->src[1]) || i->def.bit_size != 32 || n > 4) return not_flat(__LINE__);
         unsigned u = nir_src_as_uint(i->src[0]), at = nir_src_as_uint(i->src[1]); if (u > 3 || !sp->mapped_constants[st][u].ptr || at + 4 * n > sp->mapped_constants[st][u].size) return not_flat(__LINE__);
         for (int k = 0; k < n; k++) { v[i->def.index][k] = (struct lin){ 0 }; memcpy(&v[i->def.index][k].c[4], (const char *)sp->mapped_constants[st][u].ptr + at + 4 * k, 4); }
      } else if (i->intrinsic == nir_intrinsic_load_input && in) {
         if (!nir_src_is_const(i->src[0]) || i->def.bit_size != 32) return not_flat(__LINE__);
         unsigned a = nir_intrinsic_base(i) + nir_src_as_uint(i->src[0]), c = nir_intrinsic_component(i); if (a > 15 || c + n > 4) return not_flat(__LINE__); for (int k = 0; k < n; k++) v[i->def.index][k] = (struct lin){ .c[4] = in[a][c + k] };
      } else if (i->intrinsic == nir_intrinsic_load_interpolated_input && !in) for (int k = 0; k < n; k++) v[i->def.index][k] = (struct lin){ .c[4] = NAN };       /* (good for a texture's coordinate only: the colour would be no number) */
      else if (i->intrinsic == nir_intrinsic_store_output) {
         if (!nir_src_is_const(i->src[1]) || nir_src_bit_size(i->src[0]) != 32) return not_flat(__LINE__);
         unsigned l = nir_intrinsic_io_semantics(i).location + nir_src_as_uint(i->src[1]), c = nir_intrinsic_component(i); if (l > 63) return not_flat(__LINE__); *wrote |= 1ull << l;
         for (unsigned k = 0; k < nir_src_num_components(i->src[0]); k++) if (nir_intrinsic_write_mask(i) >> k & 1 && c + k < 4) out[l][c + k] = v[i->src[0].ssa->index][k];
      } else return not_flat(__LINE__);
      break; }
   case nir_instr_type_tex: {
      const nir_tex_instr *q = nir_instr_as_tex(p); if (!x || x->unit >= 0 || q->op != nir_texop_tex || q->sampler_dim != GLSL_SAMPLER_DIM_2D || q->is_array || q->is_shadow || q->texture_index > 3 || q->sampler_index != q->texture_index || q->num_srcs != 1 || q->src[0].src_type != nir_tex_src_coord || q->def.num_components != 4 || q->def.bit_size != 32) return not_flat(__LINE__);
      x->unit = q->texture_index;
      for (int k = 0; k < 2; k++) {
         nir_scalar c = nir_scalar_resolved(q->src[0].src.ssa, k); if (!nir_scalar_is_intrinsic(c) || nir_scalar_intrinsic_op(c) != nir_intrinsic_load_interpolated_input) return not_flat(__LINE__);
         const nir_intrinsic_instr *i = nir_def_as_intrinsic(c.def); if (!nir_src_is_const(i->src[1])) return not_flat(__LINE__); x->loc[k] = nir_intrinsic_io_semantics(i).location + nir_src_as_uint(i->src[1]); x->comp[k] = nir_intrinsic_component(i) + c.comp; if (x->loc[k] > 63 || x->comp[k] > 3) return not_flat(__LINE__);
      }
      for (int k = 0; k < 4; k++) { v[q->def.index][k] = (struct lin){ 0 }; v[q->def.index][k].c[k] = 1; }
      break; }
   case nir_instr_type_deref: break;                      /* (left over: textures have numbers here) */
   default: return not_flat(__LINE__);
   }
#undef SRC
   return true;
}
static bool near(float a, float b, float d) { return fabsf(a - b) <= d; }       /* (false for no number) */

static const nir_shader *plain(struct tg_variant **l, const nir_shader *nir)
{
   for (struct tg_variant *v = *l; v; v = v->next) if (v->plain) return v->plain;
   struct tg_variant *v = CALLOC_STRUCT(tg_variant); memset(&v->key, 255, sizeof v->key); v->plain = tg_plain(nir); v->next = *l; *l = v; return v->plain;
}

/* corner k's numbers of the vertex buffers are in[k]. True: it is in the list; false: it is something else, for the shaders (nothing has changed) */
static bool flat(struct softpipe_context *sp, struct tg_pipe *t, const float in[4][16][4], bool fan, bool blend, const int cut[4])
{
   const struct pipe_surface *cb = &sp->framebuffer.cbufs[0]; const struct pipe_viewport_state *vp = &sp->viewports[0]; struct lin v[LINS][4], out[64][4]; uint64_t wrote = 0; struct flat_tex x = { .unit = -1 }; float X[4], Y[4], U[2][4]; struct tg_2d_src src; struct tg_2d_rect r = { .alpha = 255, .blend = blend, .ux = 65536, .vy = 65536 };
   struct tg_shared *own; if ((t->pending && !t->flat) || FW != 1024 || !(own = straight(sp, cb))) return not_flat(__LINE__);

   const int see[4] = { ceilf(vp->translate[0] - vp->scale[0] - .5f), ceilf(vp->translate[1] - fabsf(vp->scale[1]) - .5f), ceilf(vp->translate[0] + vp->scale[0] - .5f), ceilf(vp->translate[1] + fabsf(vp->scale[1]) - .5f) };
   if (!lin_run(plain(&sp->fs->tg, sp->fs->nir), sp, NULL, v, out, &wrote, &x) || (wrote != 1ull << FRAG_RESULT_COLOR && wrote != 1ull << FRAG_RESULT_DATA0)) return not_flat(__LINE__);
   const struct lin *o = out[wrote == 1ull << FRAG_RESULT_COLOR ? FRAG_RESULT_COLOR : FRAG_RESULT_DATA0]; const float much = x.unit < 0 ? 0 : blend ? o[3].c[3] : 1; uint32_t colour = 0; const bool swap = x.unit >= 0 && o[0].c[2] != 0;      /* (red and blue change places) */
   for (int j = 0; j < (blend ? 4 : 3); j++) {
      for (int k = 0; k < 4; k++) if (!near(o[j].c[k], (swap && j != 3 ? 2 - j : j) == k ? much : 0, 1 / 1024.f)) return not_flat(__LINE__);
      if (x.unit >= 0 && !near(o[j].c[4], 0, 1 / 1024.f)) return not_flat(__LINE__);
      if (!(o[j].c[4] == o[j].c[4])) return not_flat(__LINE__);
      colour |= (uint32_t)(CLAMP(o[j].c[4], 0, 1) * 255 + .5f) << (j == 3 ? 24 : 16 - 8 * j);
   }
   if (x.unit >= 0 && !(much >= 0 && much <= 1.001f)) return not_flat(__LINE__);
   r.colour = colour; r.alpha = x.unit < 0 ? 255 : (uint32_t)(MIN2(much, 1) * 255 + .5f);

   for (int k = 0; k < 4; k++) {
      const int q = fan || k < 2 ? k : 5 - k; wrote = 0; memset(out, 0, sizeof out); if (!lin_run(plain(&sp->vs->tg, sp->vs->nir), sp, in[q], v, out, &wrote, NULL)) return not_flat(__LINE__);       /* (around the rectangle) */
      const struct lin *p = out[VARYING_SLOT_POS]; if (!near(p[3].c[4], 1, 1e-5f) || !(fabsf(p[2].c[4]) <= 1)) return not_flat(__LINE__);
      X[k] = p[0].c[4] * vp->scale[0] + vp->translate[0]; Y[k] = p[1].c[4] * vp->scale[1] + vp->translate[1]; if (!(fabsf(X[k]) < 30000 && fabsf(Y[k]) < 30000)) return not_flat(__LINE__);
      if (x.unit >= 0) for (int j = 0; j < 2; j++) U[j][k] = out[x.loc[j]][x.comp[j]].c[4];
   }
   const float e = 1 / 128.f; const bool across = near(Y[0], Y[1], e) && near(X[1], X[2], e) && near(Y[2], Y[3], e) && near(X[3], X[0], e);       /* corner 1 is beside corner 0, or above or below it */
   if (!across && !(near(X[0], X[1], e) && near(Y[1], Y[2], e) && near(X[2], X[3], e) && near(Y[3], Y[0], e))) return not_flat(__LINE__);
   r.x0 = MAX3((int)ceilf(MIN2(X[0], X[2]) - .5f), cut[0], see[0]); r.x1 = MIN3((int)ceilf(MAX2(X[0], X[2]) - .5f), cut[2], see[2]); r.y0 = MAX3((int)ceilf(MIN2(Y[0], Y[2]) - .5f), cut[1], see[1]); r.y1 = MIN3((int)ceilf(MAX2(Y[0], Y[2]) - .5f), cut[3], see[3]);
   if (r.x0 >= r.x1 || r.y0 >= r.y1) return true;         /* no pixel's middle is in it */
   if (x.unit >= 0) {
      const struct pipe_sampler_view *w = sp->sampler_views[MESA_SHADER_FRAGMENT][x.unit]; const struct pipe_sampler_state *q = sp->samplers[MESA_SHADER_FRAGMENT][x.unit]; const int size[2] = { u_minify(w->texture->width0, w->u.tex.first_level), u_minify(w->texture->height0, w->u.tex.first_level) }; int at[2], way[2];
      const int a = across ? 1 : 3, b = 4 - a; const float W = X[a] - X[0], H = Y[b] - Y[0]; if (fabsf(W) < 1 || fabsf(H) < 1) return not_flat(__LINE__);
      for (int j = 0; j < 2; j++) {                       /* texels a pixel to the right and downwards */
         const float n = size[j], dx = (U[j][a] - U[j][0]) * n / W, dy = (U[j][b] - U[j][0]) * n / H, own_ = j ? dy : dx, other = j ? dx : dy, len = j ? r.y1 - r.y0 : r.x1 - r.x0, wide = j ? r.x1 - r.x0 : r.y1 - r.y0;
         if (!near(U[j][2] - U[j][0], U[j][1] - U[j][0] + U[j][3] - U[j][0], 1e-4f) || !(fabsf(other) * wide < 1 / 64.f) || !(fabsf(fabsf(own_) - 1) * len < 1 / 64.f) || (!j && own_ < 0)) return not_flat(__LINE__);
         const float u = U[j][0] * n + dx * (r.x0 + .5f - X[0]) + dy * (r.y0 + .5f - Y[0]), fr = u - floorf(u); const bool lin = q->min_img_filter == PIPE_TEX_FILTER_LINEAR || q->mag_img_filter == PIPE_TEX_FILTER_LINEAR; if (!near(fr, .5f, lin ? 1 / 32.f : .45f)) return not_flat(__LINE__);
         at[j] = floorf(u); way[j] = own_ < 0 ? -1 : 1; const int end = at[j] + way[j] * ((int)len - 1); if (at[j] < 0 || at[j] >= n || end < 0 || end >= n) return not_flat(__LINE__);       /* (beyond its edge: for the shaders) */
      }
      int how[2]; const struct tg_texture *m = texture(sp, (struct pipe_sampler_view *)w, q->min_mip_filter != PIPE_TEX_MIPFILTER_NONE, how); if (!m) return not_flat(__LINE__);
      src = (struct tg_2d_src){ .bo = &m->bo, .at = m->at[0], .pitch = how[1], .no_alpha = !blend || how[0] & 2, .rgba = swap == (how[0] & 1) }; r.src = &src; r.u0 = (uint32_t)(at[0] - r.x0) << 16; r.vy = (uint32_t)way[1] << 16; r.v0 = (uint32_t)(at[1] - way[1] * r.y0) << 16;
   }

   if (!t->two) { if (!(t->two = tg_2d_create(ws))) return not_flat(__LINE__); }
   if (!t->pending) {                                     /* begin (as in try() below) */
      const bool same = t->held == cb->texture && t->held_stamp == softpipe_resource(cb->texture)->timestamp && t->held_format == cb->format && t->held_level == cb->level && t->held_layer == cb->first_layer && t->held_id == id_of(cb->texture); if (!t->cleared && !same) softpipe_flush(&sp->pipe, 0, NULL);
      if (!parts(t, 1, pipe_surface_width(cb), pipe_surface_height(cb))) return not_flat(__LINE__);
      t->load = t->place = false; t->direct = true; t->flat = own; t->nflat = 0;
      if (t->cleared) { struct tg_2d_rect c = { .x1 = pipe_surface_width(cb), .y1 = pipe_surface_height(cb), .alpha = 255 }; for (int j = 0; j < 3; j++) c.colour |= (uint32_t)(CLAMP(t->color.f[j], 0, 1) * 255 + .5f) << (16 - 8 * j); if (tg_2d_add(t->two, &c)) fprintf(stderr, "tinygpu: no memory\n"); }
   }
   if (tg_2d_add(t->two, &r)) fprintf(stderr, "tinygpu: no memory\n");
   t->nflat++; return true;
}

static bool places(const nir_shader *fn) { return BITSET_TEST(fn->info.system_values_read, SYSTEM_VALUE_FRAG_COORD) || fn->info.inputs_read & VARYING_BIT_POS; }      /* does it read gl_FragCoord? */
static bool try(struct softpipe_context *sp, struct tg_pipe *t, const struct pipe_draw_info *info, const struct pipe_draw_start_count_bias *dr)
{
#define CPU(...) return not_for_gpu(t, __VA_ARGS__)
   const struct pipe_framebuffer_state *fb = &sp->framebuffer; const struct pipe_surface *cb = &fb->cbufs[0]; const struct pipe_rasterizer_state *ra = sp->rasterizer; const struct pipe_depth_stencil_alpha_state *zs = sp->depth_stencil; const struct pipe_viewport_state *vp = &sp->viewports[0];
   if (!sp->vs->nir && sp->vs->shader.tokens) sp->vs->nir = tgsi_to_nir(sp->vs->shader.tokens, sp->pipe.screen, false);
   if (sp->fs && !sp->fs->nir && sp->fs->shader.tokens) sp->fs->nir = tgsi_to_nir(sp->fs->shader.tokens, sp->pipe.screen, false);
   const nir_shader *vn = sp->vs->nir, *fn = sp->fs ? sp->fs->nir : NULL; struct tg_state s; struct tg_key vk, fk; int prim = info->mode == MESA_PRIM_TRIANGLES ? TG_TRIANGLES : info->mode == MESA_PRIM_TRIANGLE_STRIP ? TG_TRIANGLE_STRIP : info->mode == MESA_PRIM_TRIANGLE_FAN ? TG_TRIANGLE_FAN : -1;

   if (prim < 0) CPU("primitive %d", info->mode);
   if (!vn || !fn || sp->gs) CPU("no NIR of a shader, or a geometry shader");
   if (fb->nr_cbufs != 1 || !cb->texture || cb->first_layer != cb->last_layer) CPU("%d pictures at once", fb->nr_cbufs);
   if (cb->texture->nr_samples > 1 || DIV_ROUND_UP(pipe_surface_width(cb), FW) * DIV_ROUND_UP(pipe_surface_height(cb), FH) > PARTS) CPU("a picture of %u x %u", pipe_surface_width(cb), pipe_surface_height(cb));
   uint8_t ch[4]; int planes = util_format_has_alpha(cb->format) && eight(cb->format, ch) ? 2 : 1;      /* (without alpha 16 bits will do: the screen has no more) */
   if ((util_format_has_alpha(cb->format) && planes == 1) || util_format_is_pure_integer(cb->format) || util_format_is_srgb(cb->format) || util_format_is_float(cb->format)) CPU("a picture of %s", util_format_short_name(cb->format));
   if (!info->instance_count) return true;
   if (info->index_size && info->primitive_restart) CPU("a restart index");
   if (sp->active_query_count || sp->num_so_targets) CPU("a query or transform feedback");
   if (ra->fill_front != PIPE_POLYGON_MODE_FILL || ra->fill_back != PIPE_POLYGON_MODE_FILL || ra->offset_tri || ra->poly_stipple_enable || ra->poly_smooth || ra->rasterizer_discard || ra->clip_plane_enable || ra->clip_halfz || !ra->depth_clip_near || !ra->half_pixel_center || ra->light_twoside) CPU("a mode of drawing triangles");
   if (ra->flatshade && fn->info.inputs_read & (VARYING_BIT_COL0 | VARYING_BIT_COL1)) CPU("flat colours without a word about it in the shader");
   bool turn = !ra->flatshade_first && fn->info.inputs_read && ({ bool f = false; nir_foreach_shader_in_variable(v, fn) f |= v->data.interpolation == INTERP_MODE_FLAT; f; });       /* flat numbers are the last corner's: begin each triangle there, for the GPU takes the first one's */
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
      if (v->texture == cb->texture && cb->level >= v->u.tex.first_level && cb->level <= (q->min_mip_filter == PIPE_TEX_MIPFILTER_NONE ? v->u.tex.first_level : v->u.tex.last_level)) CPU("a texture that is the picture itself");      /* (another level of it: that is how the levels are made) */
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
   bool many = info->instance_count > 1 || info->start_instance || (base && (BITSET_TEST(vn->info.system_values_read, SYSTEM_VALUE_VERTEX_ID) || BITSET_TEST(vn->info.system_values_read, SYSTEM_VALUE_VERTEX_ID_ZERO_BASE)));      /* instances: all their vertices one behind the other, each with its numbers */
   for (unsigned a = 0; a < sp->velems->count && a < 16; a++) many |= sp->velems->velem[a].instance_divisor != 0;
   if (many && (uint64_t)(hi - lo + 1) * info->instance_count > 65536) CPU("more than 65536 vertices in all instances");

   if (!many && !z && planes == 1 && dr->count == 4 && prim != TG_TRIANGLES && ra->cull_face == PIPE_FACE_NONE && (!s.blend || (s.src == TG_ONE && s.dst == TG_ONE_MINUS_SRC_ALPHA)) && !whole) {
      float in[4][16][4]; bool can = true; memset(in, 0, sizeof in);
      for (unsigned a = 0; a < sp->velems->count && a < 16 && can; a++) {
         const struct pipe_vertex_element *e = &sp->velems->velem[a]; const struct pipe_vertex_buffer *vb = &sp->vertex_buffer[e->vertex_buffer_index]; if (e->vertex_buffer_index >= sp->num_vertex_buffers) { can = false; break; }
         const uint8_t *from = vb->is_user_buffer ? vb->buffer.user : vb->buffer.resource ? softpipe_resource_data(vb->buffer.resource) : NULL; if (!from || util_format_is_pure_integer(e->src_format)) { can = false; break; }
         for (int k = 0; k < 4 && can; k++) { size_t at = vb->buffer_offset + e->src_offset + (size_t)e->src_stride * (base - lo + (info->index_size ? IX(k) : dr->start + k)); can = vb->is_user_buffer || at + util_format_get_blocksize(e->src_format) <= vb->buffer.resource->width0; if (can) util_format_unpack_rgba(e->src_format, in[k][a], from + at, 1); }
      }
      if (can && flat(sp, t, (const float (*)[16][4])in, prim == TG_TRIANGLE_FAN, s.blend, (const int[4]){ x0, y0, x1, y1 })) { if (!t->flat) return true; goto ready; }
   }
   if (t->pending && t->flat) tg_pipe_sync(sp);           /* the rectangles come first */

   /* begin: the picture as it is */
   bool same = t->held == cb->texture && t->held_stamp == softpipe_resource(cb->texture)->timestamp && t->held_format == cb->format && t->held_level == cb->level && t->held_layer == cb->first_layer && t->held_id == id_of(cb->texture);
   if (!t->pending) {
      if (!t->cleared && !same) {
         softpipe_flush(&sp->pipe, 0, NULL); if (!parts(t, planes, pipe_surface_width(cb), pipe_surface_height(cb))) CPU("no room for a picture"); t->load = true;
      } else { t->load = false; if (!parts(t, planes, pipe_surface_width(cb), pipe_surface_height(cb))) CPU("no room for a picture"); }
      struct tg_shared *own = straight(sp, cb); t->place = false; t->direct = own; if (own) t->load = false;
      union util_color uc; util_pack_color(t->color.f, planes == 2 ? cb->format : PIPE_FORMAT_B5G6R5_UNORM, &uc); t->fill[0] = uc.ui[0]; t->fill[1] = uc.ui[0] >> 16;
      EACH(t, j) { tg_target(t->c[j], own ? &own->b : &t->frame[j]); tg_size(t->c[j], MIN2(pipe_surface_width(cb) - j / 2 % t->cols * FW, FW), MIN2(pipe_surface_height(cb) - j / 2 / t->cols * FH, FH)); if (t->cleared && planes == 1) tg_clear(t->c[j], t->color.f[0], t->color.f[1], t->color.f[2]); else if (t->cleared) tg_clear_bits(t->c[j], uc.ui[0] >> 16 * (j % 2)); }
   }
   for (unsigned u = 0; u < 4; u++) if (BITSET_TEST(fn->info.textures_used, u)) {
      bool was = t->pending; if (!(s.tex[u] = texture(sp, sp->sampler_views[MESA_SHADER_FRAGMENT][u], sp->samplers[MESA_SHADER_FRAGMENT][u]->min_mip_filter != PIPE_TEX_MIPFILTER_NONE, NULL))) CPU("no room for a texture");
      if (was && !t->pending) u = ~0u;                    /* (what waited is drawn; the ones before are there) */
   }

   /* vertices: as they are if the shader can read them, else as floats */
   int nvb = 0; uint32_t n = hi - lo + 1;
   uint32_t each = 0;                                     /* attributes that are one instance's: bits */
   if (many) {
      const unsigned na = MIN2(sp->velems->count, 16), wide = 16 * na + 16, all = n * info->instance_count; uint8_t *d = vertices(t, wide * all, wide, &s.vbo[0], &s.vbo_at[0]); if (!d) CPU("no room for vertices");
      nvb = 1; vk.ids = 1; vk.ids_at = 4 * na; vk.ids_stride = wide;
      for (unsigned a = 0; a < na; a++) {
         const struct pipe_vertex_element *e = &sp->velems->velem[a]; const struct pipe_vertex_buffer *vb = &sp->vertex_buffer[e->vertex_buffer_index]; if (e->vertex_buffer_index >= sp->num_vertex_buffers) continue;
         const uint8_t *from = vb->is_user_buffer ? vb->buffer.user : vb->buffer.resource ? softpipe_resource_data(vb->buffer.resource) : NULL; if (!from) CPU("no vertex buffer");
         uint64_t first = e->instance_divisor ? info->start_instance : base, last = e->instance_divisor ? first + (info->instance_count - 1) / e->instance_divisor : first + n - 1, have = vb->is_user_buffer ? UINT64_MAX : vb->buffer.resource->width0, at = (uint64_t)vb->buffer_offset + e->src_offset;
         if (at + e->src_stride * last + util_format_get_blocksize(e->src_format) > have) CPU("vertices behind their buffer");
         if (e->instance_divisor) each |= 1u << a;
         for (uint32_t i = 0; i < info->instance_count; i++) {
            uint32_t p[4]; uint8_t *q = d + (size_t)wide * n * i + 16 * a; if (e->instance_divisor) util_format_unpack_rgba(e->src_format, p, from + at + e->src_stride * (first + i / e->instance_divisor), 1);
            for (uint32_t k = 0; k < n; k++, q += wide) if (e->instance_divisor) memcpy(q, p, 16); else if (!i) util_format_unpack_rgba(e->src_format, q, from + at + e->src_stride * (first + k), 1); else memcpy(q, q - (size_t)wide * n * i, 16);
         }
         vk.attr[a].kind = 4; vk.attr[a].at = 16 * a; vk.attr[a].stride = wide;
      }
      for (uint32_t i = 0; i < info->instance_count; i++) for (uint32_t k = 0; k < n; k++) { uint32_t p[4] = { base + k, i, info->start_instance, lo + k }; memcpy(d + (size_t)wide * (n * i + k) + 16 * na, p, 16); }
   } else if (vn->info.inputs_read) {                     /* numbers that lie together are copied together: glVertexAttribPointer() makes a buffer of each */
      struct { const uint8_t *from; size_t lead, end; unsigned stride, size; int kind; } q[16]; const unsigned na = MIN2(sp->velems->count, 16);
      for (unsigned a = 0; a < na; a++) {
         const struct pipe_vertex_element *e = &sp->velems->velem[a]; const unsigned vi = e->vertex_buffer_index; const struct pipe_vertex_buffer *vb = &sp->vertex_buffer[vi]; q[a].from = NULL; if (vi >= sp->num_vertex_buffers) continue;
         if (!(q[a].from = vb->is_user_buffer ? vb->buffer.user : vb->buffer.resource ? softpipe_resource_data(vb->buffer.resource) : NULL)) CPU("no vertex buffer");
         const size_t have = vb->is_user_buffer ? SIZE_MAX : vb->buffer.resource->width0; const unsigned stride = q[a].stride = e->src_stride; q[a].lead = (size_t)vb->buffer_offset + e->src_offset + (size_t)stride * base; q[a].size = util_format_get_blocksize(e->src_format); q[a].end = q[a].lead + (size_t)stride * (n - 1) + q[a].size;
         if (q[a].end > have) CPU("vertices behind their buffer");
         q[a].kind = stride & 3 || stride > 65535 ? 0 : e->src_format == PIPE_FORMAT_R32_FLOAT ? 1 : e->src_format == PIPE_FORMAT_R32G32_FLOAT ? 2 : e->src_format == PIPE_FORMAT_R32G32B32_FLOAT ? 3 : e->src_format == PIPE_FORMAT_R32G32B32A32_FLOAT ? 4 : e->src_format == PIPE_FORMAT_R8G8B8A8_UNORM ? 5 : 0;
      }
      for (unsigned a = 0; a < na; a++) if (q[a].from && !vk.attr[a].kind) {
         if (nvb == 8) CPU("more than 8 vertex buffers");
         if (q[a].kind) {
            const unsigned wide = q[a].stride ? q[a].stride : 64; size_t lead = q[a].lead, end = 0;
#define WITH(g) (q[g].from == q[a].from && q[g].kind && q[g].stride == q[a].stride && !vk.attr[g].kind && !((q[g].lead - q[a].lead) & 3))
            for (unsigned g = a + 1; g < na; g++) if (WITH(g) && q[g].lead < lead && q[g].lead + wide > q[a].lead) lead = q[g].lead;
            for (unsigned g = a; g < na; g++) if (WITH(g) && q[g].lead >= lead && q[g].lead - lead < wide) end = MAX2(end, q[g].end);
            const struct pipe_vertex_buffer *vb = &sp->vertex_buffer[sp->velems->velem[a].vertex_buffer_index]; struct softpipe_resource *o = vb->is_user_buffer ? NULL : softpipe_resource(vb->buffer.resource); int k = 4; if (o && (o->userBuffer || o->tg_maps)) o = NULL;
            if (o) for (k = 0; k < 4; k++) { const struct there *h = &t->there[k]; if (h->r == &o->base && h->stamp == o->timestamp && h->stride == q[a].stride && h->lead <= lead && end <= h->end && (lead - h->lead) % 8 == 0) { s.vbo[nvb] = h->b; s.vbo_at[nvb] = h->at + (lead - h->lead); break; } }
            if (k == 4) {
               void *d = vertices(t, end - lead, q[a].stride, &s.vbo[nvb], &s.vbo_at[nvb]); if (!d) CPU("no room for vertices"); memcpy(d, q[a].from + lead, end - lead);
               if (o) { struct there *h = &t->there[t->nthere++ % 4]; pipe_resource_reference(&h->r, &o->base); h->stamp = o->timestamp; h->stride = q[a].stride; h->lead = lead; h->end = end; h->b = s.vbo[nvb]; h->at = s.vbo_at[nvb]; }
            }
            for (unsigned g = na; g-- > a;) if (WITH(g) && q[g].lead >= lead && q[g].lead - lead < wide) vk.attr[g].kind = q[g].kind, vk.attr[g].vb = nvb, vk.attr[g].at = q[g].lead - lead, vk.attr[g].stride = q[g].stride;
#undef WITH
         } else {
            float *d = vertices(t, 16 * n, 16, &s.vbo[nvb], &s.vbo_at[nvb]); if (!d) CPU("no room for vertices");
            for (uint32_t k = 0; k < n; k++) util_format_unpack_rgba(sp->velems->velem[a].src_format, d + 4 * k, q[a].from + q[a].lead + (size_t)q[a].stride * k, 1);
            vk.attr[a].kind = 4; vk.attr[a].vb = nvb; vk.attr[a].stride = 16;
         }
         nvb++;
      }
   }
   for (int g = 0; g < 2; g++) {
      const nir_shader *q = g ? fn : vn; int st = g ? MESA_SHADER_FRAGMENT : MESA_SHADER_VERTEX; if (q->info.num_ubos > 4) CPU("more than 4 buffers of constants");
      for (int k = 0; k < 4; k++) {
         const struct tgsi_exec_consts_info *m = &sp->mapped_constants[st][k]; void *d; if (!m->ptr || !m->size || k >= MAX2(q->info.num_ubos, 1)) continue;
         struct there *h = &t->con[g][k]; const struct tg_bo **b = (g ? s.fs_ubo : s.vs_ubo) + k; u32 *at = (g ? s.fs_ubo_at : s.vs_ubo_at) + k;
         if (h->b && h->end == m->size && !memcmp((const char *)h->b->map + h->at, m->ptr, m->size)) { *b = h->b; *at = h->at; continue; }
         if (!(d = space(t, m->size, b, at))) CPU("no room for constants");
         memcpy(d, m->ptr, m->size); h->b = *b; h->at = *at; h->end = m->size;
      }
   }
   uint32_t count = dr->count, isize = info->index_size, low = lo;
   if (many || turn) {                                    /* the triangles, corner by corner */
      uint32_t nt = count < 3 ? 0 : prim == TG_TRIANGLES ? count / 3 : count - 2; if (!nt) return true;
      if (!(ix = malloc((size_t)6 * nt * info->instance_count))) CPU("no memory");
      for (uint32_t i = 0, o = 0; i < info->instance_count; i++) for (uint32_t k = 0; k < nt; k++) {
         uint32_t v[3] = { prim == TG_TRIANGLES ? 3 * k : prim == TG_TRIANGLE_FAN ? 0 : k + (k & 1), prim == TG_TRIANGLES ? 3 * k + 1 : prim == TG_TRIANGLE_FAN ? k + 1 : k + !(k & 1), prim == TG_TRIANGLES ? 3 * k + 2 : k + 2 };
         for (int j = 0; j < 3; j++) { uint32_t w = v[(j + (turn ? 2 : 0)) % 3]; ix[o++] = n * i + (isize ? IX(w) - lo : w); }
      }
      count = 3 * nt * info->instance_count; prim = TG_TRIANGLES; src = (const uint8_t *)ix; isize = 2; low = 0;
   }
#undef CPU
#define CPU(...) do { free(ix); return not_for_gpu(t, __VA_ARGS__); } while (0)
   struct tg_variant *vv = variant(sp, t, &sp->vs->tg, vn, &vk), *fv[2], *fb_[2];
   if (count <= 1024 || each) for (int l = 0; l < 64; l++) if ((fn->info.inputs_read & ~VARYING_BIT_POS) >> l & 1) for (int j = 0; j < 4; j++) {      /* (a triangle has room for few numbers; one that does not change takes 1, not 3) */
      int on = vv->on[4 * l + j]; if (on == 255 || (on && ((each >> (on - 1) / 4 & 1) || (count <= 1024 && level(&s, &vk, (on - 1) / 4, (on - 1) % 4, prim, src, isize, low, count))))) fk.flat[l / 8] |= 1u << (4 * (l % 8) + j);
   }
   for (int j = 0; j < planes; j++) {
      struct tg_key k = fk; k.half = planes == 2; if (k.half) memcpy(k.ch, ch + 2 * j, 2); if (!k.half || (k.ch[0] != 3 && k.ch[1] != 3)) k.alpha = k.asrc = k.adst = 0;
      struct tg_key p = k; p.alpha = p.asrc = p.adst = 0; k.blend = 1; k.keep = z && s.blend; fv[j] = variant(sp, t, &sp->fs->tg, fn, &p); fb_[j] = variant(sp, t, &sp->fs->tg, fn, &k);
      if (!vv->s || !fv[j]->s || !fb_[j]->s) CPU("%s shader: %.80s", !vv->s ? "vertex" : "pixel", !vv->s ? vv->why : !fv[j]->s ? fv[j]->why : fb_[j]->why);
   }
   s.vs = vv->s;
   if (!ix && info->index_size) { if (!(ix = malloc(2 * dr->count))) return false; for (unsigned k = 0; k < dr->count; k++) ix[k] = IX(k) - lo; }
   ok = true; float vx = s.viewport[0], vy = s.viewport[1];
   for (int g = 0; g < t->cols * t->rows && ok; g++) {      /* what is seen of it in each part of the picture */
      int ox = g % t->cols * FW, oy = g / t->cols * FH, a0 = MAX2(x0 - ox, 0), b0 = MAX2(y0 - oy, 0), a1 = MIN2(x1 - ox, FW), b1 = MIN2(y1 - oy, FH), ph = MIN2((int)pipe_surface_height(cb) - oy, FH); if (a0 >= a1 || b0 >= b1) continue;
      t->drawn |= 1ull << g;
      s.viewport[0] = vx - ox; s.viewport[1] = ph + vy + oy; s.scissor[0] = a0; s.scissor[1] = ph - b1; s.scissor[2] = a1 - a0; s.scissor[3] = b1 - b0;
      if (places(fn)) { float p[3] = { ox + .5f, oy + .5f, pipe_surface_height(cb) - oy - .5f }; memcpy(s.fs_push, p, sizeof p); }      /* gl_FragCoord = p[0] + column, p[1] + row, or p[2] - row (tg_nir.c) */
      for (int j = 0; j < planes && ok; j++) { s.fs = fv[j]->s; s.fs_blend = fb_[j]->s; ok = !tg_draw(t->c[2 * g + j], &s, prim, 0, count, ix); }
   }
   if (!ok) CPU("tg_draw refuses it");
   free(ix);
#undef CPU
ready:
   if (!t->pending) { t->pending = true; pthread_mutex_lock(&mx); waiting++; pthread_mutex_unlock(&mx); }
   if (!t->detached) { sp_tile_cache_set_surface(sp->cbuf_cache[0], &(struct pipe_surface){ 0 }); t->detached = true; }
   if (z) t->zgpu = true;
   if (places(fn)) t->place = true;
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
   if (!t->pending && t->cleared && sp->framebuffer.cbufs[0].texture && t->clear_stamp != softpipe_resource(sp->framebuffer.cbufs[0].texture)->timestamp) t->cleared = false;      /* (somebody has written to it since: it is not one colour any more) */
   if (try(sp, t, info, dr)) { if (debug > 2) say(sp, info, dr); return true; }
   if (sp->framebuffer.zsbuf.texture && sp->depth_stencil->stencil[0].enabled) softpipe_resource(sp->framebuffer.zsbuf.texture)->tg_stencil = -1;
   if (t->zgpu && sp->depth_stencil->depth_enabled) not_for_gpu(t, "WRONG: the CPU does not have the GPU's depths");
   tg_pipe_sync(sp); if (!t->pending) rewind_(t); t->held = NULL; t->cleared = false; if (sp->depth_stencil->depth_writemask && sp->depth_stencil->depth_enabled) t->zclean = false;
   idle(); for (unsigned u = 0; u < sp->num_sampler_views[MESA_SHADER_FRAGMENT]; u++) if (sp->sampler_views[MESA_SHADER_FRAGMENT][u]) tg_pipe_wait(sp, softpipe_resource(sp->sampler_views[MESA_SHADER_FRAGMENT][u]->texture));
   t->ncpu++; return false;
}
