/* sd.c: the SD card in the firmware: finds Linux on it (sdboot.h) and reads it into the memory. The card in its SPI mode, on the circuit's own sender (the words are explained in ../kernel/tinygpu_sd.c).
 * On circuits with sd_host the card is started with its 4 lines first (sdhost.c), and SPI is for a card that does not answer there.
 * Every block's CRC16 is checked, a wrong one is read again; every file has a sum. sd_get, sd_put, sd_key come from outside (test_sd.c puts a model of a card there). */
#include "sdboot.h"
enum { SD_SET, SD_DATA, S_CARD = 1, S_BYTES = 8, S_NEXT = 16 };
#ifndef SD_CLOCK
#define SD_CLOCK 1u		/* 1: 12.5 MHz, 2: 25 MHz */
#endif
static u32 sd_clock, sd_big, sd_again; static unsigned short sd_t[256];

static u32 xb(u32 v) { sd_put(SD_DATA, v); return sd_get(SD_DATA) & 255; }
static void bytes(void) { sd_put(SD_SET, S_CARD | S_BYTES | sd_clock << 1); }
static void let_go(void) { sd_put(SD_SET, S_BYTES | sd_clock << 1); xb(0xff); }
static int cmd(u32 c, u32 arg)
{
	u8 b[5] = { 0x40 | c, arg >> 24, arg >> 16, arg >> 8, arg }; u32 s = 0, r = 0xff;

	bytes(); xb(0xff);
	for (int i = 0; i < 5; i++) {
		xb(b[i]);
		for (int k = 7; k >= 0; k--) { s = s << 1 ^ ((b[i] >> k & 1) ^ (s >> 6 & 1) ? 9 : 0); s &= 127; }
	}
	xb(s << 1 | 1);
	if (c == 12) xb(0xff);			/* (one byte of the block that was on its way) */
	for (int i = 0; i < 16 && r & 0x80; i++) r = xb(0xff);
	return r;
}
static int sd_start(void)
{
	int i, r = 0xff; u32 v = 0;

	for (u32 k = 0; k < 256; k++) { u32 c = k << 8; for (i = 0; i < 8; i++) c = c << 1 ^ (c & 0x8000 ? 0x1021 : 0); sd_t[k] = c; }
	sd_clock = 0; sd_put(SD_SET, S_BYTES);
	for (i = 0; i < 20; i++) xb(0xff);
	for (i = 0; i < 20 && r != 1; i++) { r = cmd(0, 0); let_go(); }
	if (r != 1) return -1;			/* no card */
	r = cmd(8, 0x1aa); if (r == 1) for (i = 0; i < 4; i++) v = v << 8 | xb(0xff);
	let_go(); if (r == 1 && (v & 0xfff) != 0x1aa) return -2;
	for (i = 0; i < 5000; i++) { cmd(55, 0); let_go(); r = cmd(41, 0x40000000); let_go(); if (!r) break; if (sd_key()) return -9; }
	if (r) return -3;
	r = cmd(58, 0); for (v = 0, i = 0; i < 4; i++) v = v << 8 | xb(0xff);
	let_go(); if (r) return -4;
	sd_big = v >> 30 & 1; if (!sd_big) { r = cmd(16, 512); let_go(); if (r) return -5; }
	sd_clock = SD_CLOCK; return 0;
}
static int sd_block(u8 *p)
{
	u32 i, t = 0xff, c = 0, v; u32 *w = (u32 *)p;

	for (i = 0; i < 600000 && t == 0xff; i++) t = xb(0xff);
	if (t != 0xfe) return -1;
	sd_put(SD_SET, S_CARD | S_NEXT | sd_clock << 1); sd_put(SD_DATA, ~0u);
	for (i = 0; i < 127; i++) w[i] = sd_get(SD_DATA);
	sd_put(SD_SET, S_CARD | sd_clock << 1); w[127] = sd_get(SD_DATA); bytes(); v = xb(0xff) << 8; v |= xb(0xff);
	for (i = 0; i < 512; i++) c = (c << 8 ^ sd_t[(c >> 8 ^ p[i]) & 255]) & 0xffff;
	return c == v ? 0 : -1;
}
#include "sdhost.c"
static int sd_read(u32 at, u32 n, u8 *p)			/* n blocks; p: at a word */
{
	int tries = 0;

	if (sh_on) return sh_read(at, n, p);
	while (n) {
		int r = cmd(18, sd_big ? at : at * 512), bad = r;

		while (!bad && n) {
			bad = sd_block(p); if (bad) break;
			at++; p += 512; n--; tries = 0;
			if (!(n & 127)) { if (sd_key()) { n = 0; bad = -9; break; } }
		}
		cmd(12, 0); for (r = 0; r < 600000 && xb(0xff) != 0xff; r++) ;
		let_go(); if (bad == -9) return -9;
		if (bad) { sd_again++; if (++tries > 8) return -1; }
	}
	return 0;
}
static u32 sd_sum(const u8 *p, u32 n) { u32 s = 0; while (n--) s = s * 31 + *p++; return s; }
static int sd_head_ok(const struct sd_head *h)
{
	if (h->magic != SD_MAGIC || h->n > SD_FILES || sd_sum((const u8 *)h, 508) != h->sum) return 0;
	for (u32 i = 0; i < h->n; i++) {			/* (not over the firmware, not into the GPU's memory) */
		const struct sd_file *f = h->f + i;
		if (f->to < SD_LOW || f->to >= SD_HIGH || f->bytes > SD_HIGH - f->to || f->to & 3 || f->at >= SD_SLOT || f->bytes > (SD_SLOT - f->at) * 512u) return 0;
	}
	return 1;
}
/* A device tree written for the 50 MHz circuit: the clocks in it become this circuit's (in the memory: the card stays as it is). The card's own clock keeps its share of the bus clock. Returns how many were changed. */
static u32 be(const u32 *p) { u32 v = *p; return v >> 24 | (v >> 8 & 0xff00) | (v << 8 & 0xff0000) | v << 24; }
static int is(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }
static SMALL u32 sd_clocks(u32 *d)
{
	const char *names = (const char *)d + be(d + 3); u32 n = 0, *p = d + be(d + 2) / 4, *end = p + be(d + 9) / 4;

	if (BUS_HZ == 50000000 || be(d) != 0xd00dfeed) return 0;
	while (p < end) {
		u32 t = be(p++), v, to = 0; const char *name;

		if (t == 1) { while (!((*p - 0x01010101u) & ~*p & 0x80808080u)) p++; p++; continue; }	/* a node: its name */
		if (t == 9) break;
		if (t != 3) continue;
		v = be(p + 2); name = names + be(p + 1);
		if (be(p) == 4) {
			if (is(name, "timebase-frequency")) { if (v != 50000000) return n; to = BUS_HZ; }	/* (it comes first: cpus; another value: the tree knows its circuit) */
			else if (n && v == 50000000 && is(name, "clock-frequency")) to = BUS_HZ;
			else if (n && v && v <= 50000000 && is(name, "spi-max-frequency")) to = BUS_HZ / ((50000000 + v - 1) / v);
			if (to) { p[2] = be(&to); n++; }
		}
		p += 2 + (be(p) + 3) / 4;
	}
	return n;
}
/* 0: Linux is in the memory; else why not */
static int sd_linux(u32 *kernel, u32 *dtb)
{
	static struct sd_head h[2]; static u32 seed[128]; int e, k, ok[2], first;

	if (SH_HAS() && !sh_start()) { puts_("4 lines, "); hex(sh_get(H_CTRL)); putch('\n'); e = 0; } else e = sd_start();
	if (e == -9) return e;
	if (e) { puts_(e == -1 ? "no SD card answers\n" : "the SD card does not start\n"); return e; }
	sd_again = 0;
	for (k = 0; k < 2; k++) { e = sd_read(SD_SLOT0 + k * SD_SLOT, 1, (u8 *)(h + k)); if (e == -9) return e; ok[k] = !e && sd_head_ok(h + k); }
	if (!ok[0] && !ok[1]) { puts_("no Linux on the SD card\n"); return -6; }
	first = ok[1] && (!ok[0] || h[1].number > h[0].number);
	for (int j = 0; j < 2; j++) {
		k = first ^ j; if (!ok[k]) continue;
		puts_("Linux from the SD card, place "); putch('A' + k); puts_(", number "); hex(h[k].number); putch('\n'); e = 0;
		for (u32 i = 0; i < h[k].n && !e; i++) {
			struct sd_file *f = h[k].f + i; static u32 last[128]; u32 n = f->bytes / 512, r = f->bytes % 512;

			e = sd_read(SD_SLOT0 + k * SD_SLOT + f->at, n, (u8 *)f->to);
			if (!e && r) { e = sd_read(SD_SLOT0 + k * SD_SLOT + f->at + n, 1, (u8 *)last); for (u32 q = 0; q < r; q++) ((u8 *)f->to)[n * 512 + q] = ((u8 *)last)[q]; }
			if (e == -9) return e;
			if (e || sd_sum((u8 *)f->to, f->bytes) != f->sum) { puts_("file "); hex(i); puts_(" is wrong\n"); e = -7; }
		}
		if (e) continue;
		*kernel = h[k].kernel; *dtb = h[k].dtb;
		if (!sd_read(SD_SEED, 1, (u8 *)seed) && seed[0] == SD_SEED_MAGIC) {	/* into the device tree, where board.dts keeps 32 bytes a5 */
			u32 *d = (u32 *)*dtb, q; for (q = 0; q < 4096; q++) { u32 z = 0; while (z < 8 && d[q + z] == 0xa5a5a5a5u) z++; if (z == 8) { for (z = 0; z < 8; z++) d[q + z] = seed[1 + z]; break; } }
		}
		puts_("read again: "); hex(sd_again); puts_(" clocks "); hex(sd_clocks((u32 *)*dtb)); putch('\n'); return 0;
	}
	return -8;
}
