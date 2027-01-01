/* SPDX-License-Identifier: MIT */
/* user/tg_2d.c on the GPU model or the simulated circuit against a painter on the CPU: test_2d DIR SIMULATOR ROUNDS SEED ["window" | "page"]: random rectangles, or a window that moves over a desktop (cycles); page: one with a browser's
 * page in it (RGB565), which the DMA copies. -DDMA_LEAST=1 for tg_2d.c: it takes small rectangles too. TGM_COPY=0 (ws_sim.c) or TINYGPU_COPY=0: without it */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../user/tg_2d.h"
#include "ws_sim.h"

enum { W = 640, H = 480, FH = 480 };
static u32 seed; static u32 rnd(u32 n) { seed = seed * 1664525 + 1013904223; return (seed >> 8) % n; }
static uint16_t want[1024 * 1024]; static int fw, fh, px;	/* px: the way of the circuits with LERP8 */
static u32 div255(u32 x) { return (x + 127) / 255; }
static u32 to8(u32 v, int bits) { return bits == 5 ? (v * 255 * 2 + 31) / 62 : (v * 255 * 2 + 63) / 126; }

static u32 lerp(u32 a, u32 b, u32 v) { u32 f = v + (v >> 7), q = 0; for (int k = 0; k < 32; k += 8) q |= (((a >> k & 255) * (256 - f) + (b >> k & 255) * f + 128) >> 8) << k; return q; }
static void paint(const struct tg_2d_rect *r)
{
	for (int y = r->y0 < 0 ? 0 : r->y0; y < r->y1 && y < fh; y++) for (int x = r->x0 < 0 ? 0 : r->x0; x < r->x1 && x < fw; x++) {
		u32 c = r->colour, o = 0; uint16_t *d = want + 1024 * y + x; static const int top[3] = { 31, 63, 31 }, at[3] = { 0, 5, 11 };

		if (r->src) {
			u32 u = (r->u0 + x * r->ux + y * r->uy) >> 16, v = (r->v0 + x * r->vx + y * r->vy) >> 16; const char *p = (const char *)r->src->bo->map + r->src->at + v * r->src->pitch;

			if (r->src->rgb565) {
				u32 q = ((const uint16_t *)p)[u]; c = to8(q & 31, 5) | to8(q >> 5 & 63, 6) << 8 | to8(q >> 11, 5) << 16 | 0xFF000000;
			} else {
				c = ((const u32 *)p)[u]; if (r->src->rgba) c = (c & 0xFF00FF00) | (c >> 16 & 255) | (c & 255) << 16;
			}
			if (r->src->no_alpha || !r->blend) c |= 0xFF000000;
		}
		if (!r->blend) c |= 0xFF000000;
		if (r->blend && r->alpha != 255) {
			u32 q = 0; for (int k = 0; k < 32; k += 8) q |= div255((c >> k & 255) * r->alpha) << k;
			c = px ? lerp(0, c, r->alpha) : q;
		}
		if (px && r->blend) {
			u32 q = lerp(to8(*d & 31, 5) | to8(*d >> 5 & 63, 6) << 8 | to8(*d >> 11, 5) << 16, 0, c >> 24) + c; *d = 0;
			for (int k = 0; k < 3; k++) *d |= div255((q >> 8 * k & 255) * top[k]) << at[k];
			continue;
		}
		for (int k = 0; k < 3; k++) {
			u32 v = div255((c >> 8 * k & 255) * top[k] + (*d >> at[k] & top[k]) * (255 - (c >> 24))); o |= (v < (u32)top[k] ? v : (u32)top[k]) << at[k];
		}
		*d = o;
	}
}

static struct tg_bo *picture(struct tg_winsys *ws, u32 bytes, int alpha)
{
	struct tg_bo *b = calloc(1, sizeof *b); if (ws->create(ws, bytes, 0, b)) { printf("no memory\n"); exit(1); }
	for (u32 k = 0; k < b->size / 4; k++) { u32 a = rnd(3) ? rnd(256) : rnd(2) * 255, c = a << 24; for (int j = 0; j < 24; j += 8) c |= div255(rnd(256) * a) << j; ((u32 *)b->map)[k] = alpha ? c : rnd(1 << 24) | rnd(256) << 24; }
	return b;
}

int main(int n, char **a)
{
	int rounds = atoi(a[3]), window = n > 5, page = window && *a[5] == 'p', bad = 0; seed = atoi(a[4]); px = getenv("TINYGPU_MORE") && atoi(getenv("TINYGPU_MORE")) & 2; struct tg_winsys *ws = tg_winsys_sim(a[1], a[2]); struct tg_bo f, *pic[4], *shm = 0; struct tg_2d *g = tg_2d_create(ws); struct tg_2d_stats all = { 0 };

	if (!g || ws->create(ws, 2048 * 1024, TINYGPU_BO_SCANOUT, &f)) return 1;
	pic[0] = picture(ws, 4 * 300 * 200, 1); pic[1] = picture(ws, 4 * 300 * 200, 0); pic[2] = picture(ws, 2 * 300 * 200, 0); pic[3] = picture(ws, 4 * 64 * 64, 1);
	if (window) shm = picture(ws, page ? 2048 * 414 : 4 * 480 * 289, 0);
	for (int k = 0; k < rounds; k++) {
		fw = window || rnd(2) ? 640 : 1 + rnd(1024); fh = window || rnd(2) ? 480 : 1 + rnd(1024);
		for (u32 j = 0; j < f.size / 2; j++) want[j] = ((uint16_t *)f.map)[j] = rnd(65536);
		int m = window ? 0 : 1 + rnd(rnd(4) ? 6 : 40);
		for (int j = 0; j < m; j++) {
			struct tg_2d_rect r = { .blend = rnd(2), .alpha = rnd(3) ? 255 : rnd(256) }; struct tg_2d_src s = { 0 }; int kind = rnd(4), rw = 1 + rnd(rnd(2) ? 40 : 400), rh = 1 + rnd(rnd(2) ? 40 : 300);

			if (!r.blend) r.alpha = 255;
			r.x0 = (int)rnd(fw + 60) - 30; r.y0 = (int)rnd(fh + 60) - 30;
			u32 al = r.blend ? rnd(256) : 255; r.colour = al << 24; for (int q = 0; q < 24; q += 8) r.colour |= div255(rnd(256) * al) << q;
			if (kind) {
				u32 sw = 300, sh = 200; s.bo = pic[kind - 1]; s.pitch = kind == 3 ? 600 : 1200; s.rgb565 = kind == 3; s.no_alpha = kind == 2; s.rgba = kind != 3 && rnd(2); r.src = &s;
				int cut = rnd(100), cv = rnd(90); sw -= cut; sh -= cv; s.at = 0;
				if (rnd(3)) {					/* texel on pixel */
					rw = rw < (int)sw ? rw : (int)sw; rh = rh < (int)sh ? rh : (int)sh; r.ux = r.vy = 65536; r.u0 = (u32)(cut - r.x0) * 65536 + 32768; r.v0 = (u32)(cv - r.y0) * 65536 + 32768;
				} else {					/* scaled, turned, mirrored */
					int turn = rnd(2), mx = rnd(2), my = rnd(2); u32 su = (sw << 16) / (turn ? rh : rw), sv = (sh << 16) / (turn ? rw : rh); u32 du = mx ? -su : su, dv = my ? -sv : sv, bu = (cut << 16) + (mx ? (sw << 16) - su / 2 - 1 : su / 2), bv = (cv << 16) + (my ? (sh << 16) - sv / 2 - 1 : sv / 2);
					if (turn) r.uy = du, r.vx = dv, r.u0 = bu - r.y0 * du, r.v0 = bv - r.x0 * dv; else r.ux = du, r.vy = dv, r.u0 = bu - r.x0 * du, r.v0 = bv - r.y0 * dv;
				}
			}
			r.x1 = r.x0 + rw; r.y1 = r.y0 + rh; if (tg_2d_add(g, &r)) return 1;
			paint(&r);
		}
		if (page) {						/* borders, title, the page, the scroll bar over it; every other time only the page */
			int X = 1 + k % 3 * 16, Y = 26 + k % 5; struct tg_2d_src s = { .bo = shm, .pitch = 2048, .rgb565 = 1 }; struct tg_2d_rect r[5] = { { .x0 = X - 1, .y0 = Y - 26, .x1 = X + 601, .y1 = Y, .colour = 0xFFE0E0E0 }, { .x0 = X - 1, .y0 = Y, .x1 = X, .y1 = Y + 414, .colour = 0xFF102030 },
				{ .x0 = X + 600, .y0 = Y, .x1 = X + 601, .y1 = Y + 414, .colour = 0xFF102030 }, { .x0 = X, .y0 = Y, .x1 = X + 600, .y1 = Y + 414, .src = &s, .ux = 65536, .vy = 65536, .u0 = (u32)-X * 65536 + 32768, .v0 = (u32)-Y * 65536 + 32768 }, { .x0 = X + 590, .y0 = Y + 50, .x1 = X + 598, .y1 = Y + 90, .blend = 1, .alpha = 128, .colour = 0xFF808080 } };
			for (int q = k & 1 ? 3 : 0; q < (k & 1 ? 4 : 5); q++) { tg_2d_add(g, r + q); paint(r + q); }
		} else if (window) {					/* what labwc draws while a window moves: the old place's edge, title bar pieces, borders, the window */
			int X = 80 + 3 * k, Y = 82; struct tg_2d_src s = { shm, 0, 1920, 0, 1 }, i = { pic[3], 0, 256, 0, 0 }; struct tg_2d_rect r[16] = { { .x0 = X - 6, .y0 = Y - 4, .x1 = X + 482, .y1 = Y, .colour = 0xFF000000 }, { .x0 = X - 6, .y0 = Y, .x1 = X, .y1 = Y + 316, .colour = 0xFF102030 }, { .x0 = X, .y0 = Y, .x1 = X + 482, .y1 = Y + 26, .colour = 0xFFF0F0F0 }, { .x0 = X, .y0 = Y + 26, .x1 = X + 480, .y1 = Y + 315, .src = &s, .ux = 65536, .vy = 65536, .u0 = (u32)-X * 65536 + 32768, .v0 = (u32)-(Y + 26) * 65536 + 32768 } };
			int c = 4; for (int q = 0; q < 6; q++, c++) { int x = X + (q < 3 ? 26 * q : 480 - 26 * (q - 2)); r[c] = (struct tg_2d_rect){ .x0 = x, .y0 = Y, .x1 = x + 26, .y1 = Y + 26, .blend = 1, .alpha = 255, .src = &i, .ux = 65536, .vy = 65536, .u0 = (u32)-x * 65536 + 32768, .v0 = (u32)-Y * 65536 + 32768 }; }
			for (int q = 0; q < c; q++) { tg_2d_add(g, r + q); paint(r + q); }
		}
		if (tg_2d_flush(g, &f, fw, fh) || ws->finish(ws)) { printf("round %d: refused\n", k); return 1; }
		const struct tg_2d_stats *t = tg_2d_stats(g); all.rects += t->rects; all.passes += t->passes; all.tiles += t->tiles; all.kept += t->kept; all.copies += t->copies; all.copied += t->copied; int wrong = 0;
		for (int y = 0; y < 1024; y++) for (int x = 0; x < 1024; x++) if ((x < fw && y < fh ? want[1024 * y + x] : want[1024 * y + x]) != ((uint16_t *)f.map)[1024 * y + x]) { if (!wrong++) printf("round %d (%d x %d): %d, %d is %04x, not %04x\n", k, fw, fh, x, y, ((uint16_t *)f.map)[1024 * y + x], want[1024 * y + x]); }
		if (wrong) {
			printf("round %d: %d wrong; by tile:\n", k, wrong); bad++;
			for (int y = 0; y < fh; y += 32) { printf("%4d ", y); for (int x = 0; x < fw; x += 64) { int c = 0; for (int i = 0; i < 2048; i++) { int p = 1024 * (y + i / 64) + x + i % 64; c += want[p] != ((uint16_t *)f.map)[p]; } printf("%5d", c); } printf("\n"); }
		}
	}
	printf("%d rounds, %u rectangles, %u passes (%u keep something), %u tiles, %u by the DMA (%u pixels), %d wrong; %u cycles%s\n", rounds, all.rects, all.passes, all.kept, all.tiles, all.copies, all.copied, bad, tg_sim_cycles(), tg_sim_stray() ? ", STRAY" : ""); tg_2d_destroy(g); return bad || tg_sim_stray();
}
