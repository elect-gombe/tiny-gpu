/* memtest.c: called by the loader (J 0x10100000 N), returns the number of wrong words (0: right). N = MB | what << 28
 * what 0: every word from 0x10200000 on for N MB, by the caches, a value made of its address, then its complement; 1: the first words of every 4 KB of all of the 1 GB (an address line that is stuck or doubled);
 * 2: bytes, half words and words mixed in 1 MB, against the same in a second place; 3: the cycles of a line's fill (N MB apart: no matter), 4: of a write of a line back */
typedef unsigned u32; typedef unsigned char u8; typedef unsigned short u16;
static u32 cyc(void) { u32 v; __asm__ volatile("csrr %0, mcycle" : "=r"(v)); return v; }
static u32 f(u32 a) { return (a ^ a >> 13) * 0x9E3779B1u; }
#define FENCE() __asm__ volatile("fence" ::: "memory")
__attribute__((section(".text.start"))) u32 start(u32 n)
{
	u32 bad = 0, what = n >> 28, mb = n & 0xfff; volatile u32 *p;
	if (what == 0) {
		u32 a = 0x10200000u, e = a + (mb << 20); if (e > 0x40000000u || e < a) e = 0x40000000u;
		for (u32 inv = 0; inv < 2; inv++) { u32 x = -inv; for (p = (u32 *)a; (u32)p < e; p++) *p = f((u32)p) ^ x; FENCE(); for (p = (u32 *)a; (u32)p < e; p++) bad += *p != (f((u32)p) ^ x); }
	} else if (what == 1) {
		for (u32 a = 0; a < 0x40000000u; a += 4096) if (a < 0x10000000u || a >= 0x10110000u) *(volatile u32 *)(a + (a >> 12 & 0x3f) * 4) = f(a);
		FENCE();
		for (u32 a = 0; a < 0x40000000u; a += 4096) if (a < 0x10000000u || a >= 0x10110000u) bad += *(volatile u32 *)(a + (a >> 12 & 0x3f) * 4) != f(a);
	} else if (what == 2) {
		volatile u8 *a = (u8 *)0x11000000u; u32 r = 1; static u8 m[8192]; for (u32 k = 0; k < 8192; k++) { m[k] = 0; a[k * 133 & 0xfffff] = 0; } for (u32 k = 0; k < 8192; k++) a[k] = 0;
		for (u32 k = 0; k < 400000; k++) { r = r * 1664525u + 1013904223u; u32 at = r >> 8 & 8191, v = r >> 3; if (k % 5000 == 0) FENCE();
			switch (r >> 28 & 3) { case 0: a[at] = v; m[at] = v; break; case 1: at &= ~1u; *(volatile u16 *)(a + at) = v; m[at] = v; m[at + 1] = v >> 8; break; case 2: at &= ~3u; *(volatile u32 *)(a + at) = v; m[at] = v; m[at + 1] = v >> 8; m[at + 2] = v >> 16; m[at + 3] = v >> 24; break;
			default: bad += a[at] != m[at]; } }
		FENCE(); for (u32 k = 0; k < 8192; k++) bad += a[k] != m[k];
	} else if (what == 3) { FENCE(); u32 t = cyc(), s = 0; for (u32 k = 0; k < 4096; k++) s += *(volatile u32 *)(0x12000000u + 32 * k); return (cyc() - t) / 4096 + (s & 0); }
	else if (what == 4) { FENCE(); for (u32 k = 0; k < 1024; k++) *(volatile u32 *)(0x12000000u + 32 * k) = k; u32 t = cyc(); FENCE(); return (cyc() - t) / 1024; }
	else if (what == 5) { FENCE(); u32 t = cyc(); for (u32 k = 0; k < 65536; k++) *(volatile u32 *)(0x12000000u + 4 * k) = k; FENCE(); return (cyc() - t) / 8192; }	/* cycles a line, writing 256 KB in order */
	return bad;
}
