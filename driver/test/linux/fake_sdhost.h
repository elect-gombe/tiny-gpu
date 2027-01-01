/* SPDX-License-Identifier: MIT */
/* In place of sd_host.sv, of channel 0 of tg_dma.sv and of the card in the slot, now in SD mode. Written from the table of the circuit's registers (its points 1 to 30) and the SD association's simplified
 * specification, not from the driver. It is strict: what a careful driver would not do is BAD, even if the circuit forgives it: an order of the start that is not the specified one, a clock the card is not ready for,
 * a command in the wrong state, registers touched while they are in use, DMA and card asked for different lengths. The commands' bits are not simulated, their time is, and also when the card's bits are there to be taken.
 * Three uses: FAKE_HW: the module that is the hardware (sdhost.sh makes it; the DMA's driver and the card's both talk to it, as on the board); FAKE_ON_PC: the boot program's side (../test_sd.c); else: what a driver sees. */
#ifndef FAKE_SDHOST_H
#define FAKE_SDHOST_H
#ifdef FAKE_ON_PC
#define FK_ERR(...) printf(__VA_ARGS__)
#define fake_flip fake_flip4		/* (fake_sd.h has one, too) */
#define FK_PARAM(n, v) static unsigned int fake_##n = v
#else
#define FK_ERR pr_err
#define FK_PARAM(n, v) static unsigned int fake_##n = v; module_param_named(n, fake_##n, uint, 0644)
#include <linux/interrupt.h>
u32 fk_host_rd(u32 a); void fk_host_wr(u32 a, u32 v); u32 fk_word_rd(void); void fk_word_wr(u32 v); u32 fk_dma_rd(u32 a); void fk_dma_wr(u32 a, u32 v); void fk_line(int who, irqreturn_t (*f)(int, void *), void *arg);
#endif

#if defined(FAKE_FOR_DMA)		/* ---- what tinygpu_dma.c has in place of its registers: channel 0 is the model's, channel 1 is always at rest */
static irqreturn_t dma_irq(int irq, void *p);
static u32 rd(struct tg_dma *t, int c, u32 a) { return c ? 0 : fk_dma_rd(a); }
static void wr(struct tg_dma *t, int c, u32 a, u32 v) { if (!c) fk_dma_wr(a, v); }
static u32 word_rd(struct tg_dma *t) { fk_line(0, dma_irq, t); return fk_word_rd(); }
static void word_wr(struct tg_dma *t, u32 v) { fk_word_wr(v); }
static void fake_end(void) { fk_line(0, NULL, NULL); }

#elif !defined(FAKE_ON_PC) && !defined(FAKE_HW)	/* ---- what tinygpu_mmc.c has */
static irqreturn_t mmc_irq(int irq, void *p);
static u32 hr(struct tg_mmc *h, u32 a) { return fk_host_rd(a); }
static void hw(struct tg_mmc *h, u32 a, u32 v) { fk_host_wr(a, v); }
static u32 word_rd(struct tg_mmc *h) { fk_line(1, mmc_irq, h); return fk_word_rd(); }
static void word_wr(struct tg_mmc *h, u32 v) { fk_word_wr(v); }
static void buf_rd(struct tg_mmc *h, u32 *p, u32 bytes) { u32 i; for (i = 0; i < bytes; i += 4) *p++ = fk_host_rd(0x800 + i); }
static void buf_wr(struct tg_mmc *h, const u32 *p, u32 bytes) { u32 i; for (i = 0; i < bytes; i += 4) fk_host_wr(0x800 + i, *p++); }
static void fake_end(void) { fk_line(1, NULL, NULL); }

#else	/* ---- the model */
FK_PARAM(trip, 5); FK_PARAM(flip, 0); FK_PARAM(wflip, 0); FK_PARAM(mute, 0); FK_PARAM(dead, 0); FK_PARAM(slow, 0); FK_PARAM(cmd23, 1); FK_PARAM(hs, 1); FK_PARAM(v2, 1); FK_PARAM(left, 1); FK_PARAM(marks, 7); FK_PARAM(best, 3); FK_PARAM(deaf, 0);
/* trip: ns from the circuit to the card and back; every so many: flip, wflip: blocks read, written: one arrives wrong; mute: commands: no answer comes; dead: reads: no data comes; slow: writes: busy for 1.3 s.
 * cmd23, hs, v2: what kind of card it is; left: CTRL bit 0 as the boot program left it, 3: and a reading under way; marks: bits 18:16 of the word; best: a faster clock than this (0 .. 3) does not work, whatever the setting;
 * deaf: every so many orders to give up do nothing, nor does the next (only CTRL bit 0 helps then) */
enum { CS_IDLE, CS_READY, CS_IDENT, CS_STBY, CS_TRAN, CS_DATA, CS_RCV, CS_PRG, CS_DIS };
enum { HE_RUNS = 1, HE_DATA = 2, HE_NOANS = 4, HE_ACRC = 8, HE_DCRC = 16, HE_LATE = 32, HE_BUSY = 64, HE_ASKED = 128, HE_ERR = 0xbc };
#define FK_RCA 0x4567u
static struct {
	u8 *mem; u32 blocks; int cs; bool spi, app, fast, wide, high; u32 flags, asked, count, wrote, last, from, to; bool counted, stops; u64 free_at;		/* the card; stops: this reading or writing ends by itself; free_at: then it does, or then it is no more busy */
	const u8 *give; u32 give_n, at; bool takes; u8 regs[64]; bool to_fast;
	u32 ctrl, arg, cmd, st, resp[4], buf[512], out[512], word, err, blk, good; u64 on_at, end_at, resp_at, fast_at; bool ends, waits, news, cleared, deaf; u32 before;
	/* the circuit; buf: from the card, out: to it; ends: at end_at; waits: for the DMA; news: an end nobody has seen in STAT; cleared: the interrupt's bit, since STAT was read */
	u32 bad, cmds, reads, writes, illegal, flips, wflips, mutes, deads, slows, drops, orders;
} fk;
static u64 fk_now(void);				/* ns */
static void fk_plan(u64 ns);				/* fk_end() after so long */
static void fk_irq(void);
static void fk_bad(const char *what, u32 v) { if (fk.bad++ < 40) FK_ERR("fake_sdhost: BAD %s %x (command %u, state %d)\n", what, v, fk.cmd & 63, fk.cs); }
static u32 fk_seed = 7; static u32 fk_any(u32 n) { fk_seed ^= fk_seed << 13; fk_seed ^= fk_seed >> 17; fk_seed ^= fk_seed << 5; return fk_seed % n; }
static u32 fk_period(void) { static const u32 ns[] = { 2560, 80, 40, 20 }; return ns[fk.ctrl >> 1 & 3]; }

/* Are the card's bits steady when the circuit looks? It sends a new one with the falling edge, in high speed with the rising one: the old one is gone 2 ns after, the new one is there 14 ns after. pauses: the clock may stop between two
 * bits, then a look that belongs to the next clock finds the bit before */
static u32 fk_state(void) { if (fk.st & 2 && fk_now() >= fk.resp_at) fk.st &= ~1u; return fk.st; }	/* (the command is over before its data, without an interrupt) */
static bool fk_steady(bool pauses)
{
	int per = fk_period(), x = (fk.ctrl >> 4 & 31) * 5, from = (fk.fast ? 0 : per / 2) + fake_trip, y = ((x - from) % per + per) % per;

	return !(y >= 2 && y < 14) && !(pauses && x - from >= per + 2) && (fk.ctrl >> 1 & 3) <= fake_best;
}
static void fk_settle(void)
{
	if (fk_now() < fk.free_at)
		return;
	if (fk.cs == CS_PRG || (fk.cs == CS_DATA && fk.stops))
		fk.cs = CS_TRAN;
	else if (fk.cs == CS_DIS)
		fk.cs = CS_STBY;
}
static u32 fk_illegal(u32 c) { fk.flags |= 1u << 22; fk.illegal++; (void)c; return 0; }
static u32 fk_r1(u32 more)
{
	fk.resp[0] = fk.flags | more | (u32)fk.cs << 9 | (fk.cs == CS_PRG || fk.cs == CS_RCV ? 0 : 1u << 8) | (fk.app ? 1u << 5 : 0); fk.flags = 0; return 48;
}
static void fk_give(const u8 *p, u32 n) { fk.give = p; fk.give_n = n; }
static void fk_r2(const u8 *b) { int i; for (i = 0; i < 16; i++) fk.resp[3 - i / 4] = fk.resp[3 - i / 4] << 8 | b[i]; }
static u8 fk_crc7(const u8 *p, int n) { u8 c = 0; int k; while (n--) { c ^= *p++; for (k = 0; k < 8; k++) c = c & 0x80 ? c << 1 ^ 0x12 : c << 1; } return c | 1; }

/* The card gets a command. How many bits it answers (0: nothing; 1: 48 bits whose CRC is all ones), what in fk.resp; fk.give or fk.takes: blocks follow */
static u32 fk_card(u32 c, u32 a)
{
	bool app = fk.app; u32 clk = fk.ctrl >> 1 & 3, n, r; int was; u8 *g = fk.regs;

	fk.cmds++; fk.give = NULL; fk.takes = false; fk.app = false;
	if (fk.spi)
		return 0;				/* (DAT3 is high: not chosen) */
	fk_settle(); was = fk.cs;
	if ((c == 0 || fk.cs < CS_STBY) && clk)
		fk_bad("clock above 400 kHz before the card has its address", clk);
	if (clk == 3 && !fk.fast && c)
		fk_bad("50 MHz without high speed", clk);
	if (fk.cs == CS_IDLE && fk_now() - fk.on_at < 74 * 2560)
		fk_bad("less than 74 clocks before the first command", (u32)(fk_now() - fk.on_at));
	if (c != 12 && c != 13 && c != 0 && c != 55 && fk.counted && c != 18 && c != 25)
		fk.counted = false;
	if (c == 0 && fk.before != 12)
		fk_bad("CMD0 without CMD12 before it: the card may still be sending", fk.before);
	fk.before = c;
	if (c == 0) {
		fk.cs = CS_IDLE; fk.fast = fk.wide = fk.counted = false; fk.asked = 0; fk.flags = 0; fk.high = false; fk.last = 0; return 0;
	}
	if (app && c == 41) {
		if (fk.cs != CS_IDLE)
			return fk_illegal(c);
		if (!(a & 0xff8000)) {
			fk.resp[0] = 0x00ff8000; return 1;		/* (only asked) */
		}
		if (!(a & 0x300000))
			fk_bad("a voltage that is not there", a);
		if (fake_v2 && !(fk.last && a >> 30 & 1))
			return fk.resp[0] = 0x00ff8000, 1;		/* (a large card never gets ready for one who does not know it) */
		if (++fk.asked < 4)
			return fk.resp[0] = 0x00ff8000, 1;
		fk.cs = CS_READY; fk.high = fake_v2; fk.resp[0] = 0x80ff8000 | (fk.high ? 1u << 30 : 0); return 1;
	}
	if (app) switch (c) {
	case 6: if (fk.cs != CS_TRAN) return fk_illegal(c); if (a != 0 && a != 2) fk_bad("bus width", a); fk.wide = a == 2; fk.app = true; r = fk_r1(0); fk.app = false; return r;
	case 13: case 22: case 51: if (fk.cs != CS_TRAN) return fk_illegal(c);
		memset(g, 0, 64); fk.app = true; r = fk_r1(0); fk.app = false;
		if (c == 13) { g[0] = fk.wide ? 0x80 : 0; fk_give(g, 64); } else if (c == 51) { g[0] = 2; g[1] = 0x35; g[2] = fake_v2 ? 0x80 : 0; g[3] = fake_cmd23 && fake_v2 ? 2 : 0; fk_give(g, 8); }
		else { g[0] = fk.wrote >> 24; g[1] = fk.wrote >> 16; g[2] = fk.wrote >> 8; g[3] = fk.wrote; fk_give(g, 4); }
		fk.cs = CS_DATA; fk.stops = true; return r;
	case 23: case 42: if (fk.cs != CS_TRAN) return fk_illegal(c); fk.app = true; r = fk_r1(0); fk.app = false; return r;
	}						/* (others: as without CMD55) */
	switch (c) {
	case 2: if (fk.cs != CS_READY) return fk_illegal(c); memcpy(g, "\x03TGFAKE4\x10\x00\x00\x00\x01\x01\x9c", 15); g[15] = fk_crc7(g, 15); fk_r2(g); fk.cs = CS_IDENT; return 136;
	case 3: if (fk.cs != CS_IDENT && fk.cs != CS_STBY) return fk_illegal(c); r = fk_r1(0); fk.resp[0] = FK_RCA << 16 | (r = fk.resp[0], (r & 0x1fff) | (r >> 8 & 0xc000) | (r >> 6 & 0x2000)); fk.cs = CS_STBY; return 48;
	case 7: if (a >> 16 == FK_RCA) { if (fk.cs != CS_STBY && fk.cs != CS_DIS) return fk_illegal(c); r = fk_r1(0); fk.cs = CS_TRAN; return r; }
		if (fk.cs == CS_TRAN || fk.cs == CS_DATA) fk.cs = CS_STBY; else if (fk.cs == CS_PRG) fk.cs = CS_DIS; else if (fk.cs != CS_STBY) fk_illegal(c); return 0;
	case 8: if (fk.cs != CS_IDLE || !fake_v2) return fk_illegal(c); if ((a & 0xf00) != 0x100) return 0; fk.last = 1; fk.resp[0] = a & 0xfff; return 48;
	case 9: case 10: if (fk.cs != CS_STBY) return fk_illegal(c); if (a >> 16 != FK_RCA) return 0;
		if (c == 10) { memcpy(g, "\x03TGFAKE4\x10\x00\x00\x00\x01\x01\x9c", 15); }
		else if (fake_v2) { n = fk.blocks / 1024 - 1; memcpy(g, "\x40\x0e\x00\x32\x5b\x59\x00\x00\x00\x00\x7f\x80\x0a\x40\x00", 15); g[7] = n >> 16 & 63; g[8] = n >> 8; g[9] = n; }
		else { n = fk.blocks / 512 - 1; memcpy(g, "\x00\x26\x00\x32\x5b\x59\x80\x00\x00\x03\xff\x80\x0a\x40\x00", 15); g[6] |= n >> 10 & 3; g[7] = n >> 2; g[8] = n << 6; }	/* (units of 512 blocks) */
		g[15] = fk_crc7(g, 15); fk_r2(g); return 136;
	case 12: if (fk.cs != CS_DATA && fk.cs != CS_RCV) return fk_illegal(c);
		r = fk_r1(0); fk.counted = false;
		if (was == CS_DATA) fk.cs = CS_TRAN; else { fk.cs = CS_PRG; if (fk.free_at < fk_now() + 300000) fk.free_at = fk_now() + 300000; }
		return r;
	case 13: if (fk.cs < CS_STBY) return fk_illegal(c); if (a >> 16 != FK_RCA) return 0; return fk_r1(0);
	case 16: if (fk.cs != CS_TRAN) return fk_illegal(c); if (a != 512) fk_bad("block length", a); return fk_r1(0);
	case 55: if (fk.cs == CS_READY || fk.cs == CS_IDENT) return fk_illegal(c); if (a >> 16 != (fk.cs == CS_IDLE ? 0 : FK_RCA)) return 0; fk.app = true; return fk_r1(0);
	}
	if (fk.cs != CS_TRAN)
		return fk_illegal(c);
	switch (c) {
	case 6: r = fk_r1(0); memset(g, 0, 64); g[1] = 100; g[13] = fake_hs ? 3 : 1; g[12] = 0x80; n = a & 15; if (n == 15) n = fk.fast; else if (n > (fake_hs ? 1u : 0u)) n = 15;
		g[16] = n; fk.to_fast = a >> 31 && n == 1; if (a >> 31 && n == 0) fk.fast = false; fk_give(g, 64); fk.cs = CS_DATA; fk.stops = true; return r;
	case 23: if (!fake_cmd23 || !fake_v2) return fk_illegal(c); fk.counted = true; fk.count = a; return fk_r1(0);
	case 32: case 33: case 38: if (c == 32) fk.from = a; else if (c == 33) fk.to = a;
		if (c == 38) {
			if (!fk.high) { fk.from /= 512; fk.to /= 512; }
			if (fk.from > fk.to || fk.to >= fk.blocks) { fk_bad("erase", fk.from); return fk_r1(1u << 27); }
			r = fk_r1(0); memset(fk.mem + 512ul * fk.from, 0, 512ul * (fk.to - fk.from + 1)); fk.cs = CS_PRG; fk.free_at = fk_now() + 2000000; return r;
		}
		return fk_r1(0);
	case 17: case 18: case 24: case 25:
		if (!fk.high) { if (a % 512) fk_bad("address of a small card", a); a /= 512; }
		if (a >= fk.blocks) return fk_r1(1u << 31);
		r = fk_r1(0); fk.at = a; fk.stops = c == 17 || c == 24 || fk.counted; fk.counted = fk.counted && (c == 18 || c == 25);
		if (c < 20) { fk_give(fk.mem + 512ul * a, 512); fk.cs = CS_DATA; } else { fk.takes = true; fk.cs = CS_RCV; fk.wrote = 0; }
		return r;
	}
	return fk_illegal(c);				/* (5, 52, 1: no such card) */
}

/* the circuit gets a command: what will come of it, and when */
static void fk_begin(u32 v)
{
	static const u32 lens[] = { 512, 64, 8, 4 }; u32 c = v & 63, kind = v >> 6 & 3, dir = v >> 9 & 3, dma = v >> 11 & 1, len = v >> 14 & 1 ? 0 : lens[v >> 12 & 3], n = v >> 16, bits, i, per = fk_period(), w; u64 t; bool heard, gaps = fk.ctrl >> 10 & 1;

	fk.deaf = false;
	if (fk_state() & 3) {				/* point 26: ignored, no interrupt. (Without data while data moves it is allowed: nobody here does that, so this model cannot) */
		fk_bad("CMD while one runs", v); return;
	}
	if (!(fk.ctrl & 1)) {				/* point 27 */
		fk_bad("CMD while the pins are not ours", v); fk.cmd = v & 0xffff; fk.err = HE_ASKED; fk.st = 1; fk_plan(1000); return;
	}
	if (gaps && (dir > 1 || dma || n > 1)) fk_bad("CTRL bit 10 is only for reading one block", v);
	if (!gaps && dir == 1 && fk_steady(false) && !fk_steady(true)) fk_bad("data with a setting that is a clock late", fk.ctrl);
	if (gaps) per *= 2;
	if (fk.st & HE_ERR && dma)
		fk_bad("the last error still stands (rule 6)", fk.st);
	fk.cmd = v; fk.err = 0; fk.blk = len; fk.good = 0; fk.waits = false; fk.st = 1;
	if (v & 0x8000 || !len || dir == 3 || (dir && !n) || (!dir && (n || dma || v >> 12 & 7)) || (dir && v & 256))
		fk_bad("CMD's bits", v);
	if (dir && (!n || (!dma && n * len > 2048))) {	/* rule 1: does not start */
		fk.err = HE_ASKED; fk_plan(1000); return;
	}
	bits = fk_card(c, fk.arg); t = (48 + 10) * per;
	if (bits && !kind)
		fk_bad("an answer the circuit was not told of", v);
	if (bits == 136 && kind != 2) fk_bad("a long answer", v);
	if (bits == 48 && kind != 1) fk_bad("a short answer with a CRC", v);
	if (bits == 1 && kind != 3) fk_bad("an answer without a CRC", v);
	if (bits && kind != 2) fk.resp[1] = bits == 1 ? 63 : c;
	heard = fk_steady(gaps);
	if (kind && !bits) {
		fk.err |= HE_NOANS; t += 128 * per;
	} else if (kind) {
		t += (bits == 136 ? 136 : 48) * per;
		if (!heard) fk.err |= fk_any(3) ? HE_ACRC : HE_NOANS;
		else if (fake_mute && fk.ctrl & 6 && ++fk.mutes % fake_mute == 0) fk.err |= HE_NOANS;
	}
	if (fk.err && kind) for (i = 0; i < 4; i++) fk.resp[i] = ~fk.resp[i];
	fk.resp_at = fk_now() + t;
	if (fk.cs == CS_PRG && v & 256 && !fk.err) {	/* rule 11: at most about 1 s */
		u64 b = fk.free_at > fk_now() + t ? fk.free_at - fk_now() - t : 0;

		if (b > 1000000000ull) { b = 1000000000ull; fk.err |= HE_LATE; }
		t += b;
	}
	if (fk.give || fk.takes) {
		w = len * 8 * per / (fk.ctrl & 8 ? 4 : 1) + 24 * per;
		if (!dir) fk_bad("the card has data for nobody", v);
		else if (dir != (fk.give ? 1u : 2u)) fk_bad("the data's direction", v);
		if (!!(fk.ctrl & 8) != fk.wide) { fk_bad("the card and the circuit use different widths", fk.ctrl); heard = false; }
		if (fk.give && fk.give_n != len) fk_bad("the length of this answer", len);
		if (!fk.takes && fk.give_n == 512 && fk.give == fk.regs) fk_bad("length", len);
		if ((c == 17 || c == 24) && n != 1) fk_bad("blocks of a command for one", n);
		if (fk.counted && fk.count != n) fk_bad("not the number of CMD23", n);
		if (!fk.err) {
			fk.st |= 2;
			for (i = 0; i < n; i++, t += w) {
				if (len == 512 && fk.at + i >= fk.blocks) { fk.err |= HE_LATE; t += 250000000; break; }
				if (fk.give && fake_dead && len == 512 && i == 0 && ++fk.deads % fake_dead == 0) { fk.err |= HE_LATE; t += 250000000; break; }
				if (!heard || (dma && n > 4 && !fk_steady(true) && i > 3 && !fk_any(8))) { fk.err |= HE_DCRC; break; }
				if (fk.give && len == 512 && fake_flip && ++fk.flips % fake_flip == 0) { fk.err |= HE_DCRC; break; }
				if (fk.takes && fake_wflip && ++fk.wflips % fake_wflip == 0) { fk.err |= HE_DCRC; break; }
				fk.good++;
			}
			if (fk.takes && fake_slow && ++fk.slows % fake_slow == 0 && !fk.err) { fk.free_at = fk_now() + t + 1300000000; t += 1000000000; fk.err |= HE_LATE; }
			else if (fk.takes) t += 200000;
			t += fk.give ? 100000 : 0;		/* (what the card needs to find it) */
			if (fk.give && fk.stops) fk.free_at = fk_now() + t + (n - fk.good) * (u64)w;	/* (after an error it sends the rest although nobody listens) */
		} else if (fk.stops)
			fk.free_at = fk_now() + t + 200000 + w;	/* (it sends its block although nobody listens) */
	} else if (dir) {
		if (!fk.err) { fk.err |= dir == 1 ? HE_LATE : HE_DCRC; t += dir == 1 ? 250000000 : 0; }	/* (a card that has none: out of its range) */
		fk.st |= 2;
	}
	if (dir) fk.st |= 2;
	fk.waits = dir && dma; fk_plan(t);
}
/* its data is over: what the card and the buffer have then */
static void fk_data_end(const u8 *from)
{
	u32 c = fk.cmd & 63, n = fk.cmd >> 16, i; bool whole = fk.good == n && !(fk.err & (HE_NOANS | HE_ACRC));

	if (fk.give) {
		for (i = 0; i < 512; i++) fk.buf[i] = 0xdeadbeef;
		if (!(fk.cmd >> 11 & 1)) memcpy(fk.buf, fk.give, (size_t)fk.good * fk.blk);
		if (fk.blk == 512) fk.reads += fk.good;
		if (c == 6 && fk.to_fast && fk.stops && !(fk.err & (HE_NOANS | HE_ACRC))) { fk.fast = true; fk.fast_at = fk_now(); }
		if (whole && fk.stops) { fk.cs = CS_TRAN; fk.counted = false; }
		else if (fk.stops && (c == 17 || fk.blk != 512) && !(fk.err & (HE_NOANS | HE_ACRC))) fk.cs = CS_TRAN;
	} else if (fk.takes && !(fk.err & (HE_NOANS | HE_ACRC))) {
		memcpy(fk.mem + 512ul * fk.at, from, 512ul * fk.good); fk.writes += fk.good; fk.wrote = fk.good;
		if (fk.err & HE_LATE) fk.cs = fk.stops ? CS_PRG : CS_RCV; else if (fk.stops && (whole || c == 24)) { fk.cs = CS_TRAN; fk.counted = false; }
	} else if (fk.takes && c == 24)
		;					/* (it still waits for the block; only CMD12 or CMD0 help) */
}
static void fk_end(void)				/* STAT, the interrupt */
{
	if (fk.cmd >> 9 & 3 && !(fk.err & HE_ASKED) && !(fk.cmd >> 11 & 1))
		fk_data_end((const u8 *)fk.out);
	fk.st = fk.err; fk.ends = false; fk.news = true; fk.word |= 16; fk_irq();
}
static u32 fk_get(u32 a)
{
	bool data = fk_state() & 2;

	if (a >= 0x800) {
		if (data) fk_bad("the buffer read while data moves", a);
		return a < 0x1000 && !(a & 3) ? fk.buf[(a - 0x800) / 4] : (fk_bad("address", a), 0);
	}
	switch (a) {
	case 0: return fk.ctrl;
	case 12: fk_settle();
#ifndef FAKE_ON_PC						/* (the boot program knows no interrupts) */
		if ((fk.st & 3 || fk.news) && !fk.cleared) fk_bad("STAT read before the interrupt's bit was cleared (point 24)", fk.st);
#endif
		fk.cleared = false; fk.news = fk.news && fk.st & 3;
		return fk.st | (fk.cs == CS_PRG || fk.cs == CS_DIS || (fk.cs == CS_DATA && fk_any(2)) ? HE_BUSY : 0);	/* (it is the line itself: it moves with the data) */
	case 16: case 20: case 24: case 28: if (fk.st & 1) fk_bad("the answer read too early", a); return fk.resp[(a - 16) / 4];
	}
	fk_bad("register read", a); return 0;
}
static void fk_drop(void);
static void fk_put(u32 a, u32 v)
{
	if (a >= 0x800 && a < 0x1000 && !(a & 3)) {
		if (fk.st & 2) fk_bad("the buffer written while data moves", a);
		fk.out[(a - 0x800) / 4] = v; return;
	}
	switch (a) {
	case 0:
		if (v & ~0x7ffu) fk_bad("CTRL", v);
		if (fk.fast && (v >> 1 & 3) == 3 && (fk.ctrl >> 1 & 3) != 3 && fk_now() - fk.fast_at < 8 * fk_period()) fk_bad("50 MHz less than 8 clocks after CMD6 (point 30)", (u32)(fk_now() - fk.fast_at));
		if (fk.st & 3 && (v ^ fk.ctrl) & 0x5ff && v & 1) fk_bad("CTRL changed while a command runs", v);
		if (v & 1 && !(fk.ctrl & 1)) fk.on_at = fk_now();
		fk.ctrl = v & 0x5ff;
		if (!(v & 1) && fk.st & 3 && !fk.deaf) fk_bad("bit 0 taken away while a command runs", fk.cmd);
		if (!(v & 1)) { if (fk.st & 3 && fk.cs == CS_DATA && fk.stops) fk.cs = CS_TRAN; fk.st &= ~3u; fk.ends = fk.waits = fk.news = false; }
		fk.deaf = v >> 9 & 1 && fk.st & 3;		/* (fk_drop() ends this) */
		if (v & 1 && v >> 9 & 1 && fk.st & 3 && (!fake_deaf || ++fk.orders < fake_deaf || fk.orders % fake_deaf > 1)) { fk.drops++; fk_drop(); }
		return;
	case 4: if (fk_state() & 1) { fk_bad("ARG while a command runs (point 26)", v); return; } fk.arg = v; return;
	case 8: fk_begin(v); return;
	case 12: if (fk.st & 3) fk_bad("STAT written while a command runs", v); fk.st &= 3; return;
	}
	fk_bad("register written", a);
}
/* a long reading that nobody ended, as after a reset in the middle of it */
static void fk_running(void) { fk.ctrl = 0xd; fk.cs = CS_TRAN; fk.wide = true; fk.high = fake_v2; fk.arg = 64; fk_begin(18 | 1 << 6 | 1 << 9 | 1 << 11 | 20000u << 16); fk.bad = 0; }
static void fk_power(u8 *mem, u32 blocks) { fk.mem = mem; fk.blocks = blocks; fk.cs = CS_IDLE; }

#ifdef FAKE_ON_PC			/* ---- time goes on with each access: 100 ns */
static u64 fk_time; static u64 fk_now(void) { return fk_time; }
static void fk_plan(u64 ns) { fk.ends = true; fk.end_at = fk_time + ns; }
static void fk_irq(void) { }
static void fk_drop(void) { fk.err = 0; if (fk.cs == CS_DATA && fk.stops) fk.cs = CS_TRAN; fk.st = 0; fk.ends = false; fk.news = true; fk.word |= 16; }
#undef fake_flip
static void fk_pass(void) { fk_time += 100; if (fk.ends && fk_time >= fk.end_at) fk_end(); }
static u32 fk_host_get(u32 a) { fk_pass(); return fk_get(a); }
static void fk_host_put(u32 a, u32 v) { fk_pass(); fk_put(a, v); }

#else					/* ---- the module: time is the kernel's; and the DMA's channel 0 */
#include <linux/module.h>
#include <linux/vmalloc.h>
#include <linux/hrtimer.h>
#include <linux/io.h>
#define FD_PRINT pr_err
#define FM(a) ((u8 *)phys_to_virt(a))
#include "../fake_dma.h"
FK_PARAM(mb, 96); FK_PARAM(lose, 0); FK_PARAM(derr, 0); FK_PARAM(hang, 0); FK_PARAM(twice, 0);	/* every so many: interrupts do not come; transfers give one in the middle, too, as when a CMD12 ends their data; starts of the DMA end with an error in the middle; do nothing until they are stopped */
module_param_named(bad, fk.bad, uint, 0444); module_param_named(commands, fk.cmds, uint, 0444); module_param_named(reads, fk.reads, uint, 0444); module_param_named(writes, fk.writes, uint, 0444); module_param_named(illegal, fk.illegal, uint, 0444);
module_param_named(drops, fk.drops, uint, 0444); module_param_named(ctrl, fk.ctrl, uint, 0444); module_param_named(dma_bad, fd_bad, uint, 0444);
static struct { u32 head, st, done, starts, loses, bytes; bool hangs, errs; u32 twices; u64 rest; } fc; static struct hrtimer fk_t, fc_t; static struct { irqreturn_t (*f)(int, void *); void *arg; } fk_who[2];
static u64 fk_now(void) { return ktime_get_ns(); }
static void fk_irq(void)			/* the line both share: it stays up as long as a bit stands */
{
	int i, n = 0; bool any = true;

	if (fake_lose && ++fc.loses % fake_lose == 0)
		return;
	while (fk.word & 0x1c && any && n++ < 10)
		for (i = 0, any = false; i < 2; i++) if (fk_who[i].f && fk_who[i].f(13, fk_who[i].arg) == IRQ_HANDLED)
			any = true;
	if (fk.word & 0x1c && fk_who[0].f && fk_who[1].f)
		fk_bad("nobody takes the interrupt", fk.word);
}
static void fk_start(u64 ns)			/* the card's side: fk_work() after so long, and once before it if that is wanted */
{
	fc.rest = fk.st & 2 && fake_twice && ++fc.twices % fake_twice == 0 ? ns / 2 : 0; fk.ends = true; hrtimer_start(&fk_t, ns_to_ktime(ns - fc.rest), HRTIMER_MODE_REL_HARD);
}
static void fk_plan(u64 ns)
{
	bool dma = fk.waits; u64 early = ns;

	if (!dma) { fk_start(ns); return; }
	if (!(fc.st & 1)) { fk_bad("the DMA was not started before the card (rule 6)", fc.st); return; }
	if (fc.bytes != (fk.cmd >> 16) * fk.blk) fk_bad("the DMA and the card have different lengths", fc.bytes);
	if (fc.hangs) return;
	if (fk.takes && fk.err & HE_LATE) early = 300000;	/* (the DMA is ready long before a card that is busy) */
	else if (fk.takes) early = ns - min(ns, (u64)100000);
	else early = fk_any(2) && !fk.err ? ns + 1 + fk_any(60000) : ns - min(ns, (u64)fk_any(20000));
	hrtimer_start(&fc_t, ns_to_ktime(early), HRTIMER_MODE_REL_HARD); fk_start(ns);
}
static void fc_end(u32 st) { fc.st = st; fk.word |= 4; fk_irq(); }
static enum hrtimer_restart fc_work(struct hrtimer *t)	/* the DMA's part: whole records, as far as there are good blocks */
{
	u32 have = fk.good * fk.blk, k = 0, row; bool all = !(fk.err & ~HE_LATE) || (fk.takes && !(fk.err & (HE_NOANS | HE_ACRC)) && (fk.cmd >> 16) - fk.good <= 4);

	if (!(fc.st & 1))
		return HRTIMER_NORESTART;
	if (fk.takes && all) have = fc.bytes;		/* (the last ones wait in the buffer when the card finds one wrong) */
	fd_card_at = 0; if (fk.give) memcpy(fd_card, fk.give, fk.give_n == 512 ? have : min(have, 64u));
	while (fc.head) {
		row = fd_rd(fc.head + 20, 2);
		if (fc.errs && k++ >= 1) {			/* rule 7: the card's side is not told, and waits */
			hrtimer_try_to_cancel(&fk_t); fk.ends = false; fc_end(2); return HRTIMER_NORESTART;
		}
		if (fd_card_at + row > have) {
			if (fk.takes && have > fd_card_at) fd_step(fc.head);	/* (the good blocks at its start did reach the card) */
			fc_end(4); return HRTIMER_NORESTART;	/* rule 4 */
		}
		if ((fd_rd(fc.head + 4, 4) & 15) != (fk.give ? 3u : 4u)) fk_bad("a record of the other direction", fc.head);
		fc.head = fd_step(fc.head); fc.done++;
	}
	fc_end(0); return HRTIMER_NORESTART;
}
static enum hrtimer_restart fk_work(struct hrtimer *t)
{
	if (!fk.ends)
		return HRTIMER_NORESTART;
	if (fc.rest) { hrtimer_forward_now(t, ns_to_ktime(fc.rest)); fc.rest = 0; fk.word |= 16; fk_irq(); return HRTIMER_RESTART; }
	if (fk.waits) {
		if (fk.takes && fc.st & 1) { hrtimer_forward_now(t, ns_to_ktime(20000)); return HRTIMER_RESTART; }	/* (no card has it before the DMA gave it) */
		fk_data_end(fd_card);
	}
	fk_end(); return HRTIMER_NORESTART;
}
static void fk_drop(void)
{
	hrtimer_try_to_cancel(&fk_t); fk.err = 0;
	if (fk.cs == CS_DATA && fk.stops) fk.cs = CS_TRAN;
	if (fk.waits && fk.takes) fk.wrote = 0;
	fk.st = 0; fk.ends = false; fk.news = true; fk.word |= 16; fk_irq();
}
u32 fk_host_rd(u32 a) { unsigned long f; u32 v; local_irq_save(f); v = fk_get(a); local_irq_restore(f); return v; } EXPORT_SYMBOL_GPL(fk_host_rd);
void fk_host_wr(u32 a, u32 v) { unsigned long f; local_irq_save(f); fk_put(a, v); local_irq_restore(f); } EXPORT_SYMBOL_GPL(fk_host_wr);
u32 fk_word_rd(void) { return fk.word | (fake_marks & 7) << 16; } EXPORT_SYMBOL_GPL(fk_word_rd);
void fk_word_wr(u32 v) { unsigned long f; local_irq_save(f); if (v & ~0x1fu) fk_bad("the word", v); if (v & 16) fk.cleared = true; fk.word &= ~(v & 0x1f); local_irq_restore(f); } EXPORT_SYMBOL_GPL(fk_word_wr);
u32 fk_dma_rd(u32 a) { return a == 0 ? fc.head : a == 4 ? READ_ONCE(fc.st) : a == 8 ? fc.done : 0; } EXPORT_SYMBOL_GPL(fk_dma_rd);
void fk_dma_wr(u32 a, u32 v)
{
	unsigned long f; u32 r;

	local_irq_save(f);
	if (a == 0) {
		if (fc.st & 1) fk_bad("HEAD while the DMA works", v);
		fc.head = v; fc.starts++; fc.hangs = fake_hang && fc.starts % fake_hang == 0; fc.errs = fake_derr && fc.starts % fake_derr == 0; fc.bytes = 0;
		for (r = v; r && !(r & 31) && fc.bytes < 1u << 21; r = fd_rd(r, 4)) fc.bytes += fd_rd(r + 20, 2) * fd_rd(r + 22, 2);
		if (fk.st & HE_ERR) fc_end(4); else fc.st = 1;	/* rule 6 */
	} else if (a == 4 && v & 1 && fc.st & 1) {
		hrtimer_try_to_cancel(&fc_t); hrtimer_try_to_cancel(&fk_t); fk.ends = false; fc_end(8);
	}
	local_irq_restore(f);
}
EXPORT_SYMBOL_GPL(fk_dma_wr);
void fk_line(int who, irqreturn_t (*fn)(int, void *), void *arg) { unsigned long f; local_irq_save(f); fk_who[who].f = fn; fk_who[who].arg = arg; local_irq_restore(f); } EXPORT_SYMBOL_GPL(fk_line);
static int __init fk_init(void)
{
	u8 *m = vzalloc((unsigned long)fake_mb << 20);

	fd_card = vzalloc(1 << 20); if (!m || !fd_card) return -ENOMEM;
	fk_power(m, fake_mb * 2048); fk.ctrl = fake_left & 1; hrtimer_init(&fk_t, CLOCK_MONOTONIC, HRTIMER_MODE_REL_HARD); hrtimer_init(&fc_t, CLOCK_MONOTONIC, HRTIMER_MODE_REL_HARD); fk_t.function = fk_work; fc_t.function = fc_work; if (fake_left > 1) fk_running(); return 0;
}
static void __exit fk_exit(void) { hrtimer_cancel(&fk_t); hrtimer_cancel(&fc_t); vfree(fk.mem); vfree(fd_card); }
module_init(fk_init); module_exit(fk_exit); MODULE_LICENSE("Dual MIT/GPL"); MODULE_DESCRIPTION("a model of the circuit's SD card side");
#endif
#endif
#endif
