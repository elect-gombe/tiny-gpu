/* sdhost.c: the SD card with 4 data lines on the circuit's sd_host (its registers: ../kernel/tinygpu_mmc.c), for the firmware's reader in sd.c. No DMA: at most 4 blocks a command, through the circuit's 2 KB; the circuit
 * checks the CRCs. sh_get, sh_put, SH_HAS come from outside on a PC (test_sd.c).
 * Bit 0 of CTRL tells Linux who has the card: 1: it answered here, 0: it is in SPI mode, or Linux knows only that. A card once in SPI mode stays there until its power goes: so this is tried first, and SPI only after it. */
enum { H_CTRL, H_ARG, H_CMD, H_STAT, H_RESP, H_BUF = 512, H_R1 = 1 << 6, H_BUSY = 1 << 8, H_READ = 1 << 9 };
#ifndef SH_HAS
#define SH_HAS() (R32(MARKS) >> 17 & 1)		/* (circuits without it have a 0 there, and the GPU's registers where it would be) */
static u32 sh_get(int a) { return R32(SDHOST + 4 * a); }
static void sh_put(int a, u32 v) { R32(SDHOST + 4 * a) = v; }
#endif
#ifdef __riscv
#define SMALL __attribute__((optimize("Os"), noinline))	/* (the firmware is 12 KB, and is sent over the serial line) */
#else
#define SMALL
#endif
static u32 sh_on, sh_big;

/* time: in 5 ns after the card's clock rises; | 64: the clock pauses half of the time (only to look for the right one) */
static void sh_set(u32 clock, u32 time) { sh_put(H_CTRL, 1 | clock << 1 | (clock ? 8 : 0) | time << 4); }
static SMALL u32 sh_wait(u32 what, u32 n) { u32 s; while ((s = sh_get(H_STAT)) & what && --n) ; return s; }
/* What runs is given up (bit 9). Bit 0 goes off and on only if that does not help: it cuts the clock short, and the card and the pins may drive against each other. Nothing may be written to ARG and CMD while one runs */
static SMALL u32 sh_halt(void)
{
	u32 c = sh_get(H_CTRL);

	sh_put(H_CTRL, c | 512); if (sh_wait(3, 1u << 16) & 3) { sh_put(H_CTRL, c & ~1u); sh_get(H_STAT); sh_put(H_CTRL, c); }
	return 1;
}
static SMALL u32 sh_cmd(u32 c, u32 arg)			/* 0, or what was wrong */
{
	u32 s;

	sh_put(H_STAT, 0); sh_put(H_ARG, arg); sh_put(H_CMD, c); s = sh_wait(3, 1u << 24);	/* (the circuit gives up after 1 s) */
	return s & 3 ? sh_halt() : s & 0xbc;
}
static SMALL u32 sh_blocks(u32 at, u32 n, u32 *p)		/* n: 1 .. 4; p: at a word, or 0 */
{
	u32 e = sh_cmd((n > 1 ? 18 : 17) | H_R1 | H_READ | n << 16, sh_big ? at : at * 512);

	if (!e && p) for (u32 i = 0; i < n * 128; i++) p[i] = sh_get(H_BUF + i);
	if (e || n > 1) { sh_cmd(12 | H_R1 | H_BUSY, 0); sh_wait(64, 1u << 20); }
	return e;
}
/* When to look at what the card sends, at 25 MHz, else 12.5: from the latest setting down, the first row of them that works, no more of it than one clock is long, and its middle */
static SMALL int sh_tune(void)
{
	for (u32 clock = 2; clock; clock--) {
		u32 n = 0, top = 0, late = 0;

		for (u32 t = 32; t-- && n < 16 / clock && late < 8;) {
			sh_set(clock, t | 64);
			u32 e = sh_blocks(SD_SEED, 1, 0);
			if (!e && !n++) top = t;
			if (e && n) break;
			late += e >> 5 & 1;
		}
		if (n) { sh_set(clock, top - n / 2); return 0; }
	}
	return -1;
}
static SMALL int sh_start(void)				/* 0: the card is ready here */
{
	u32 i, two, rca;

	sh_on = 0; if (sh_get(H_CTRL) & 1 && sh_get(H_STAT) & 3) sh_halt();	/* (from before a reset) */
	sh_set(0, 16); for (i = 0; i < 20000; i++) sh_get(H_STAT);		/* (74 clocks and more) */
	sh_cmd(12 | H_R1 | H_BUSY, 0); sh_cmd(0, 0); two = 0;	/* (the card may still be sending from before; else it does not answer the 12) */
	 for (i = 0; i < 3 && !two; i++) two = !sh_cmd(8 | H_R1, 0x1aa) && (sh_get(H_RESP) & 0xfff) == 0x1aa;
	for (i = 0; i < 3000; i++) {
		if (sh_cmd(55 | H_R1, 0) && sh_cmd(55 | H_R1, 0)) goto no;
		if (!sh_cmd(41 | 3 << 6, two << 30 | 0xff8000) && sh_get(H_RESP) >> 31) break;
	}
	if (i == 3000) goto no;
	sh_big = sh_get(H_RESP) >> 30 & 1;
	if (sh_cmd(2 | 2 << 6, 0) || sh_cmd(3 | H_R1, 0)) goto no;
	rca = sh_get(H_RESP) & 0xffff0000u;
	if (sh_cmd(7 | H_R1 | H_BUSY, rca) || (!sh_big && sh_cmd(16 | H_R1, 512)) || sh_cmd(55 | H_R1, rca) || sh_cmd(6 | H_R1, 2) || sh_tune()) goto no;
	sh_on = 1; return 0;
no:	sh_put(H_CTRL, 0); return -1;
}
static SMALL int sh_read(u32 at, u32 n, u8 *p)
{
	int tries = 0;

	while (n) {
		u32 k = n < 4 ? n : 4;

		if (sh_blocks(at, k, (u32 *)p)) { sd_again++; if (++tries > 8) return -1; if (tries == 4 && sh_tune()) return -1; continue; }
		at += k; p += 512 * k; n -= k; tries = 0;
		if (!(n & 124) && sd_key()) return -9;
	}
	return 0;
}
/* before Linux starts, however it came here: a kernel whose device tree has the driver for this gets the card with 4 lines, another one in SPI mode */
static SMALL void sh_give(u32 dtb)
{
	const u8 *p = (const u8 *)dtb; u32 n, i, k = 0;

	if (!SH_HAS()) return;
	for (n = p[2] << 8 | p[3], i = 0; i < n && k < 8; i++) for (k = 0; k < 8 && p[i + k] == "138k-mmc"[k]; k++) ;
	if (k < 8) { if (sh_get(H_CTRL) & 1 && sh_get(H_STAT) & 3) sh_halt(); sh_put(H_CTRL, 0); sh_on = 0; }
	else if (!sh_on) sh_start();
}
