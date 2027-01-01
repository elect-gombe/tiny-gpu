/* load.c: gets the kernel, the device tree and the first files over the serial line, in blocks with a sum each (tgl.cs is the other side). Also: reads memory back, runs a small program.
 *  ?            -> "TGFW", the version, 'h' or 's' (the chip's UART, or the line by software)
 *  B addr len ~(addr+len)  data  sum   -> K or N (send the block again)        sum: s = s * 31 + byte
 *  S addr len   -> the sum of what is in the memory (4 bytes)
 *  R addr len   -> the bytes, their sum
 *  J addr       -> calls it (a0 = argument), its value (4 bytes)
 *  C from to len -> copies in the memory, K
 *  U oversample divisor  -> K, then at the new speed (BUS_HZ / oversample / divisor; the chip's UART only)
 *  D            -> K, then Linux from the SD card (sd.c), if there is one; else back to here. The same if nobody says anything for WAIT_CARD seconds after the start
 *  G kernel dtb ~(kernel+dtb)  -> K, Linux starts */
#ifndef SOFT_BAUD
#define SOFT_BAUD 230400u
#endif
#ifndef CPU_HZ
#define CPU_HZ 800000000u
#endif
static u32 cyc(void) { return csrr(mcycle); }
static int soft;
#ifdef BOARD
#define IO ((volatile u32 *)0xF8000000u)
#define BITC (CPU_HZ / SOFT_BAUD)
static void until(u32 t) { while ((int)(cyc() - t) < 0) ; }
static void soft_put(int c) { u32 v = (c & 255) << 1 | 0x200, t = cyc(); for (int i = 0; i < 10; i++) { IO[132] = v & 1; v >>= 1; t += BITC; until(t); } }
static int soft_get(u32 wait)
{
	u32 t0 = cyc(), t, v = 0;
	while (IO[0] & 0x80) if (cyc() - t0 > wait) return -1;
	t = cyc() + BITC / 2;
	for (int i = 0; i < 8; i++) { t += BITC; until(t); v |= (IO[0] >> 7 & 1) << i; }
	t += BITC / 2 + BITC / 4; until(t); return v;		/* (inside of the stop bit) */
}
static void speed(u32 os, u32 div) { UREG(1) = 0; UREG(3) = 0x83; R32(UART - 0x20 + 0x14) = os; UREG(0) = div; UREG(1) = 0; UREG(3) = 3; UREG(2) = 7; UREG(4) = 3; }
static void uart_init(void)
{
	UREG(7) = 0x5a; soft = (UREG(7) & 255) != 0x5a; if (soft) { IO[132] = 1; return; }
	speed(OVERSAMPLE, DIVISOR);
}
#else
static void soft_put(int c) { (void)c; }
static int soft_get(u32 wait) { (void)wait; return -1; }
static void speed(u32 os, u32 div) { (void)os; (void)div; }
static void uart_init(void) { UREG(1) = 0; UREG(2) = 7; }
#endif
static int rx(u32 wait) { u32 t; if (soft) return soft_get(wait); t = cyc(); while (!(UREG(5) & 1)) if (cyc() - t > wait) return -1; return UREG(0) & 255; }
static void tx(int c) { if (soft) soft_put(c); else { while (!(UREG(5) & 0x20)) ; UREG(0) = c & 255; } }
static void tx32(u32 v) { for (int i = 0; i < 4; i++, v >>= 8) tx(v); }
static int rx32(u32 *v) { u32 r = 0; for (int i = 0; i < 4; i++) { int c = rx(CPU_HZ / 10); if (c < 0) return -1; r |= (u32)c << (8 * i); } *v = r; return 0; }
static void drain(void) { while (rx(CPU_HZ / 100) >= 0) ; }
static u32 memsum(u32 a, u32 n) { u32 s = 0; const u8 *p = (const u8 *)a; while (n--) s = s * 31 + *p++; return s; }

#ifdef BOARD
#define SD_LOW 0x10100000u
#define SD_HIGH 0x40000000u
#ifndef WAIT_CARD
#define WAIT_CARD 4u
#endif
static u32 sd_get(int a) { return IO[392 + a]; }
static void sd_put(int a, u32 v) { IO[392 + a] = v; }
static int sd_key(void) { return !soft && UREG(5) & 1; }		/* (somebody on the serial line wants the loader) */
#include "sd.c"
static int card(u32 *kernel, u32 *dtb) { if (!(IO[0] >> 26 & 1)) { puts_("this circuit has no SD card slot\n"); return -1; } return sd_linux(kernel, dtb); }
#else
#define WAIT_CARD 0u
static int card(u32 *kernel, u32 *dtb) { (void)kernel; (void)dtb; return -1; }
#endif
static int load(u32 *kernel, u32 *dtb)
{
	int alone = WAIT_CARD > 0;

	for (;;) {
		u32 a, n, k, s = 0; int c = rx(alone ? WAIT_CARD * CPU_HZ : ~0u >> 1);

		if (alone && c < 0 && !card(kernel, dtb)) return 0;
		alone = 0;
		switch (c) {
		case '?': tx('T'); tx('G'); tx('F'); tx('W'); tx('1'); tx(soft ? 's' : 'h'); break;
		case 'B': if (rx32(&a) || rx32(&n) || rx32(&k) || k != ~(a + n)) goto bad;
			{ u8 *p = (u8 *)a, *e = p + n; for (; p < e; p++) { c = rx(CPU_HZ / 10); if (c < 0) goto bad; *p = c; s = s * 31 + (u32)c; } }
			if (rx32(&k) || k != s) goto bad;
			tx('K'); break;
		case 'S': if (rx32(&a) || rx32(&n)) goto bad;
			__asm__ volatile("fence" ::: "memory"); tx32(memsum(a, n)); break;
		case 'R': if (rx32(&a) || rx32(&n)) goto bad;
			for (k = 0; k < n; k++) { u32 b = ((const volatile u8 *)a)[k]; s = s * 31 + b; tx(b); } tx32(s); break;
		case 'J': if (rx32(&a) || rx32(&n)) goto bad;
			__asm__ volatile("fence\n fence.i" ::: "memory"); tx32(((u32 (*)(u32))a)(n)); break;
		case 'D': tx('K'); if (!card(kernel, dtb)) return 0;
			break;
		case 'G': if (rx32(&a) || rx32(&n) || rx32(&k) || k != ~(a + n)) goto bad;
			tx('K'); *kernel = a; *dtb = n; return 0;
		case 'C': if (rx32(&a) || rx32(&n) || rx32(&k)) goto bad;		/* from a to n, k bytes */
			for (u32 i = 0; i < k; i += 4) *(u32 *)(n + i) = *(u32 *)(a + i);
			tx('K'); break;
		case 'U': if (rx32(&a) || rx32(&n)) goto bad;
			tx('K'); while (!soft && !(UREG(5) & 0x40)) ;
			if (!soft) speed(a, n);
			break;
		default: break;
		bad:	drain(); tx('N');
		}
	}
}
