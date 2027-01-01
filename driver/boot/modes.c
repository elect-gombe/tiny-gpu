/* modes.c: does the CPU stop when it goes to machine mode and back all the time while its programs run at high virtual addresses (as Linux does)? Run by the loader at 0x10100000.
 * argument: rounds (in 1024s, 16 bits) | what << 16. The value: wrong words (0: right); 0xbad000cc: an exception cc. No answer: the CPU stopped.
 * what: 1 code at 0xc0000000, 2 at 0x95000000, 4 at 0x55000000, 8 at 0xf0000000 (none: at its physical address); 16 lines written back by the supervisor's command; 32 sfence.vma;
 * 64 random reads and writes through the same addresses; 128 no branch prediction; 256 4 KB pages for the data; 512 "fence iorw" now and then;
 * 1024 the physical 0x80000000-0xbfffffff shut by the PMP, for machine mode too (it stays so until the next reset) */
typedef unsigned int u32;
#define CODE 0x10800000u
#define DATA 0x20000000u
#define PT 0x10700000u
#define K 0x9E3779B1u
#define csrr(c) ({ u32 v_; __asm__ volatile("csrr %0, " #c : "=r"(v_)); v_; })
#define csrw(c, v) __asm__ volatile("csrw " #c ", %0" :: "r"(v))
static inline u32 rnd(u32 *s) { u32 x = *s; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return *s = x; }
u32 start(u32 arg) __attribute__((section(".text.unlikely.start")));
u32 run_s(u32 fn, u32 a, u32 b, u32 sp);
__asm__(".text\n.balign 4\nrun_s:\n la t0, ctx\n sw ra, 0(t0)\n sw sp, 4(t0)\n sw s0, 8(t0)\n sw s1, 12(t0)\n sw s2, 16(t0)\n sw s3, 20(t0)\n sw s4, 24(t0)\n sw s5, 28(t0)\n sw s6, 32(t0)\n sw s7, 36(t0)\n sw s8, 40(t0)\n"
 " sw s9, 44(t0)\n sw s10, 48(t0)\n sw s11, 52(t0)\n csrr t1, mscratch\n sw t1, 56(t0)\n csrr t1, mtvec\n sw t1, 60(t0)\n la t1, traps\n csrw mtvec, t1\n la t1, mst + 4096\n csrw mscratch, t1\n"
 " csrw mepc, a0\n li t1, 0x1888\n csrc mstatus, t1\n li t1, 0x800\n csrs mstatus, t1\n mv a0, a1\n mv a1, a2\n mv sp, a3\n la ra, over\n mret\n"
 "over: li a7, 1\n ecall\n"
 ".balign 4\ntraps: csrrw sp, mscratch, sp\n addi sp, sp, -80\n sw ra, 0(sp)\n sw t0, 4(sp)\n sw t1, 8(sp)\n sw t2, 12(sp)\n sw a0, 16(sp)\n sw a1, 20(sp)\n sw a2, 24(sp)\n sw a3, 28(sp)\n sw a4, 32(sp)\n sw a5, 36(sp)\n sw a6, 40(sp)\n sw a7, 44(sp)\n"
 " sw t3, 48(sp)\n sw t4, 52(sp)\n sw t5, 56(sp)\n sw t6, 60(sp)\n mv a0, sp\n call handler\n bnez a0, back\n lw ra, 0(sp)\n lw t0, 4(sp)\n lw t1, 8(sp)\n lw t2, 12(sp)\n lw a0, 16(sp)\n lw a1, 20(sp)\n lw a2, 24(sp)\n lw a3, 28(sp)\n lw a4, 32(sp)\n"
 " lw a5, 36(sp)\n lw a6, 40(sp)\n lw a7, 44(sp)\n lw t3, 48(sp)\n lw t4, 52(sp)\n lw t5, 56(sp)\n lw t6, 60(sp)\n addi sp, sp, 80\n csrrw sp, mscratch, sp\n mret\n"
 "back: lw a0, 16(sp)\n la t0, ctx\n lw t1, 56(t0)\n csrw mscratch, t1\n lw t1, 60(t0)\n csrw mtvec, t1\n li t1, 0x1800\n csrs mstatus, t1\n lw ra, 0(t0)\n lw sp, 4(t0)\n lw s0, 8(t0)\n lw s1, 12(t0)\n lw s2, 16(t0)\n lw s3, 20(t0)\n lw s4, 24(t0)\n lw s5, 28(t0)\n lw s6, 32(t0)\n lw s7, 36(t0)\n"
 " lw s8, 40(t0)\n lw s9, 44(t0)\n lw s10, 48(t0)\n lw s11, 52(t0)\n ret\n.bss\n.balign 16\nctx: .space 64\nmst: .space 4096\n.text\n");
extern char over[];
static volatile u32 seen[16];
/* some ways through the handler, as a firmware has them: calls, returns, a jump by a table */
static u32 __attribute__((noinline)) way0(u32 x) { return x * 3 + 1; }
static u32 __attribute__((noinline)) way1(u32 x) { return way0(x) ^ 0x55; }
static u32 __attribute__((noinline)) way2(u32 x) { return way1(x) + way0(x); }
static u32 (*volatile ways[4])(u32);
u32 handler(u32 *f)
{
	u32 c = csrr(mcause);
	if (c == 9 && f[11] == 1) return 1;
	if (c != 9) { f[4] = 0xbad00000 | (c & 255); return 1; }
	csrw(mepc, csrr(mepc) + 4);
	seen[f[11] & 15]++; f[5] = ways[f[4] & 3](f[4]);
	return 0;
}
static u32 __attribute__((noinline)) loop(u32 arg, u32 off)
{
	u32 what = arg >> 16, n = (arg & 0xffff) * 1024, s = 0x12345678u ^ arg, bad = 0, sum = 0;
	for (u32 i = 0; i < n; i++) {
		sum += ((u32 (*)(u32))(CODE + off + (rnd(&s) & 0x3ffe0)))(i) - i - 6;
		if (!(i & 3)) { register u32 a0 __asm__("a0") = i, a1 __asm__("a1") = 0, a7 __asm__("a7") = 2 + (s >> 29); __asm__ volatile("ecall" : "+r"(a0), "+r"(a1) : "r"(a7) : "memory"); sum += a0 - i; }
		if (what & 64) { volatile u32 *d = (volatile u32 *)(DATA + (what & 256 ? 0x80000000u - DATA : off)); u32 at = rnd(&s) & 0x7fffff; if (d[at] != at * K) bad++; d[at] = at * K; }
		if ((what & 16) && !(i & 7)) { __asm__ volatile("csrw 0x80b, %0\n csrw 0x80c, %1" :: "r"(DATA + (what & 256 ? 0x80000000u - DATA : off) + (rnd(&s) & 0x1ffffe0)), "r"(1)); }
		if ((what & 32) && !(i & 127)) __asm__ volatile("sfence.vma");
		if ((what & 512) && !(i & 255)) __asm__ volatile("fence iorw, iorw");
	}
	return bad + sum;
}
u32 start(u32 arg)
{
	u32 what = arg >> 16, i, off = 0, g; static u32 stack[2048]; volatile u32 *c = (volatile u32 *)CODE, *r = (volatile u32 *)PT, *t = (volatile u32 *)(PT + 4096), *d = (volatile u32 *)DATA;
	ways[0] = way0; ways[1] = way1; ways[2] = way2; ways[3] = way0;
	for (i = 0; i < 65536; i++) c[i] = (i & 7) < 6 ? 0x00150513u : 0x00008067u;
	if (what & 64) for (i = 0; i < 8u << 20; i++) d[i] = i * K;
	if (what & 1) off = 0xc0000000u - 0x10000000u;
	if (what & 2) off = 0x95000000u - 0x10000000u;
	if (what & 4) off = 0x55000000u - 0x10000000u;
	if (what & 8) off = 0xf0000000u - 0x20000000u;		/* (all of DATA has to fit) */
	for (i = 0; i < 1024; i++) r[i] = 0;
	for (i = 0; i < 256; i++) r[i] = i << 20 | 0xcf;
	if (off) for (i = 0x10000000 >> 22; i < 0x24000000 >> 22; i++) r[((i << 22) + off) >> 22] = i << 20 | 0xcf;
	if (what & 256) { for (i = 0; i < 8; i++) r[512 + i] = (PT + 4096 * (i + 1)) >> 12 << 10 | 1; for (i = 0; i < 8192; i++) t[i] = (DATA + 4096 * i) >> 12 << 10 | 0xc7; }
	if (what & 1024) { csrw(pmpaddr1, ~0u); csrw(pmpcfg0, 0x1f1f); csrw(pmpaddr0, 0x27ffffffu); csrw(pmpcfg0, 0x1f98); } else { csrw(pmpaddr0, ~0u); csrw(pmpcfg0, 0x1f); }
	if (what & 128) __asm__ volatile("csrc 0x7d0, %0" :: "r"(8));
	__asm__ volatile("fence iorw, iorw\n fence.i"); csrw(satp, 0x80000000u | PT >> 12); __asm__ volatile("sfence.vma");
	g = run_s((u32)loop + off, arg, off, (u32)(stack + 2048));
	csrw(satp, 0); __asm__ volatile("sfence.vma"); if (what & 128) __asm__ volatile("csrs 0x7d0, %0" :: "r"(8));
	return g;
}
