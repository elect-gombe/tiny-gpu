/* mprv.c: does a store "as the interrupted program would" (mstatus.MPRV, fw.S) always write its own value? Run by the loader at 0x10100000, argument: rounds in 1024s | what << 24.
 * what, in bits: 1 a load of the word before, 2 the page is forgotten first (sfence.vma), 4 the line is thrown out first, 8 a fence between the store and the end of MPRV, 16 a fence before the store too,
 * 32 loads are tested in place of stores. The value: wrong words, those that got MPRV's own bits (0x20000) << 16 */
typedef unsigned int u32;
#define DATA 0x20000000u
#define WORDS (8u << 20)
#define PT 0x10700000u
#define K 0x9E3779B1u
static inline u32 rnd(u32 *s) { u32 x = *s; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return *s = x; }
#define ST(n, a, b) __asm__(".balign 32\n .rept " #n "\n c.nop\n .endr\n st" #n b ":\n la t0, 9f\n csrrw t1, mtvec, t0\n li t2, 0x20000\n" a " csrs mstatus, t2\n sw a1, 0(a0)\n" a " csrc mstatus, t2\n csrw mtvec, t1\n li a0, 0\n ret\n .balign 4\n9: j 9b\n");
#define LD(n, a, b) __asm__(".balign 32\n .rept " #n "\n c.nop\n .endr\n ld" #n b ":\n la t0, 9f\n csrrw t1, mtvec, t0\n li t2, 0x20000\n" a " csrs mstatus, t2\n lw a3, 0(a0)\n" a " csrc mstatus, t2\n sw a3, 0(a1)\n csrw mtvec, t1\n li a0, 0\n ret\n .balign 4\n9: j 9b\n");
#define ALL(F, a, b) F(0, a, b) F(1, a, b) F(2, a, b) F(3, a, b) F(4, a, b) F(5, a, b) F(6, a, b) F(7, a, b)
ALL(ST, "", "p") ALL(ST, "fence\n", "f") ALL(LD, "", "p") ALL(LD, "fence\n", "f")
#define N(x) int x(u32, u32);
#define N8(p, b) N(p##0##b) N(p##1##b) N(p##2##b) N(p##3##b) N(p##4##b) N(p##5##b) N(p##6##b) N(p##7##b)
#define L8(p, b) { p##0##b, p##1##b, p##2##b, p##3##b, p##4##b, p##5##b, p##6##b, p##7##b }
N8(st, p) N8(st, f) N8(ld, p) N8(ld, f)
u32 start(u32 arg) __attribute__((section(".text.unlikely.start")));
u32 start(u32 arg)
{
	int (*const f[4][8])(u32, u32) = { L8(st, p), L8(st, f), L8(ld, p), L8(ld, f) };
	u32 what = arg >> 24, n = (arg & 0xffffff) * 1024, s = 0x12345678u ^ arg, bad = 0, own = 0, i; volatile u32 *d = (volatile u32 *)DATA, *r = (volatile u32 *)PT, *t = (volatile u32 *)(PT + 4096);
	for (i = 0; i < WORDS; i++) d[i] = i * K;
	for (i = 0; i < 1024; i++) r[i] = 0;
	for (i = 0; i < 8; i++) r[512 + i] = (PT + 4096 * (i + 1)) >> 12 << 10 | 1;
	for (i = 0; i < 8192; i++) t[i] = (DATA + 4096 * i) >> 12 << 10 | 0xc7;
	__asm__ volatile("fence\n fence.i\n csrc mstatus, %0\n csrs mstatus, %1\n csrw satp, %2\n sfence.vma" :: "r"(0x1800), "r"(0x800), "r"(0x80000000u | PT >> 12));
	for (i = 0; i < n; i++) {
		u32 at = rnd(&s) & (WORDS - 1), v = rnd(&s), g = 0, a = 0x80000000u + 4 * at;
		if (v == 0x20000) v = 1;
		if (what & 1) f[3][0](a, (u32)&g);
		if (what & 2) __asm__ volatile("sfence.vma");
		if (what & 4) { (void)d[(at ^ 0x4000) & (WORDS - 1)]; (void)d[(at ^ 0x8000) & (WORDS - 1)]; (void)d[(at ^ 0xc000) & (WORDS - 1)]; (void)d[(at ^ 0x10000) & (WORDS - 1)]; (void)d[(at ^ 0x14000) & (WORDS - 1)]; }
		if (what & 32) { d[at] = v; f[what & 8 ? 3 : 2][i & 7](a, (u32)&g); } else { f[what & 8 ? 1 : 0][i & 7](a, v); g = d[at]; }
		if (g != v) { bad++; if (g == 0x20000 || g == 0xa0000) own++; }
	}
	__asm__ volatile("csrw satp, zero\n sfence.vma\n csrs mstatus, %0" :: "r"(0x1800));
	return own << 16 | (bad & 0xffff);
}
