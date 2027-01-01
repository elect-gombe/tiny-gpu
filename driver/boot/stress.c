/* stress.c: does the CPU ever stop waiting for the memory? Run by the loader at 0x10100000, argument: rounds (in 1024s, 24 bits) | what << 24. The value: wrong words (0: right). No answer: it stopped.
 * what, in bits: 1 fetch from 256 KB of code (instruction lines are missed), 2 random reads and rewrites of words, halves and bytes in 32 MB, 4 fences (they empty the data cache),
 * 8 single lines written back by command, 16 the GPU's state and the clock in between, 32 reads and writes through page tables in the memory (the walker reads them) */
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
#define CODE 0x10800000u
#define DATA 0x20000000u
#define WORDS (8u << 20)
#define PT 0x10700000u
#define K 0x9E3779B1u
static inline u32 rnd(u32 *s) { u32 x = *s; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return *s = x; }
u32 start(u32 arg) __attribute__((section(".text.start")));
u32 start(u32 arg)
{
	u32 what = arg >> 24, n = (arg & 0xffffff) * 1024, s = 0x12345678u ^ arg, bad = 0, i, sum = 0; volatile u32 *d = (volatile u32 *)DATA;
	if (what & 1) {				/* 8192 lines: addi a0, a0, 1 (six times); ret */
		volatile u32 *c = (volatile u32 *)CODE; for (i = 0; i < 65536; i++) c[i] = (i & 7) < 6 ? 0x00150513u : 0x00008067u;
	}
	if (what & 34) for (i = 0; i < WORDS; i++) d[i] = i * K;
	if (what & 32) {			/* 4 KB pages for DATA's 32 MB at 0x80000000: tables at PT + 4 KB.., all bits set */
		volatile u32 *r = (volatile u32 *)PT, *t = (volatile u32 *)(PT + 4096); for (i = 0; i < 1024; i++) r[i] = 0;
		for (i = 0; i < 8; i++) r[512 + i] = (PT + 4096 * (i + 1)) >> 12 << 10 | 1;
		for (i = 0; i < 8192; i++) t[i] = (DATA + 4096 * i) >> 12 << 10 | 0xc7;
	}
	__asm__ volatile("fence\n fence.i");
	if (what & 32) __asm__ volatile("csrw pmpaddr0, %1\n csrw pmpcfg0, %2\n csrw satp, %0\n sfence.vma" :: "r"(0x80000000u | PT >> 12), "r"(~0u), "r"(0x1f));
	for (i = 0; i < n; i++) {
		if (what & 1) sum += ((u32 (*)(u32))(CODE + (rnd(&s) & 0x3ffe0)))(i) - i - 6;
		if (what & 2) { u32 at = rnd(&s) & (WORDS - 1), v = at * K; if (d[at] != v) bad++;
			switch (s >> 28 & 3) { case 0: d[at] = v; break; case 1: ((volatile u16 *)(d + at))[s >> 27 & 1] = v >> (s >> 27 & 1) * 16; break; case 2: ((volatile u8 *)(d + at))[s >> 26 & 3] = v >> (s >> 26 & 3) * 8; break; default: break; } }
		if (what & 32) { u32 at = rnd(&s) & (WORDS - 1), v = at * K, g, a = 0x80000000u + 4 * at, m = 0x20000, p = 0x1800, o = 0x800;
			__asm__ volatile("csrc mstatus, %3\n csrs mstatus, %4\n csrs mstatus, %2\n lw %0, 0(%1)\n sw %0, 0(%1)\n csrc mstatus, %2\n csrs mstatus, %3" : "=&r"(g) : "r"(a), "r"(m), "r"(p), "r"(o) : "memory"); if (g != v) bad++; }
		if ((what & 8) && !(i & 3)) { __asm__ volatile("csrw 0x7cb, %0\n csrw 0x7cc, %1" :: "r"(DATA + (rnd(&s) & 0x1ffffe0)), "r"(1)); }
		if ((what & 4) && !(i & 63)) __asm__ volatile("fence");
		if ((what & 16) && !(i & 15)) { sum += 0 & *(volatile u32 *)0xF8000000u; sum += 0 & *(volatile u32 *)0xE6000000u; }
	}
	if (what & 32) __asm__ volatile("csrw satp, zero\n sfence.vma");
	return bad + sum;
}
