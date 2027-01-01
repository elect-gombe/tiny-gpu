/* fw.c: the machine-mode firmware under Linux on the GW5AST-138's RISC-V (and in QEMU's "virt", to try it): the few SBI calls a kernel for one CPU needs, the timer,
 * and the atomic instructions this CPU can not do (noatomic.py gave them the opcode 0x6b, which traps). BOARD: also gets the kernel from the flash or the serial line (load.c). */
typedef unsigned int u32; typedef unsigned long long u64; typedef unsigned char u8;
#include "map.h"
#define csrr(c) ({ u32 v_; __asm__ volatile("csrr %0, " #c : "=r"(v_)); v_; })
#define csrw(c, v) __asm__ volatile("csrw " #c ", %0" :: "r"(v))
#define csrs(c, v) __asm__ volatile("csrs " #c ", %0" :: "r"(v))
#define csrc(c, v) __asm__ volatile("csrc " #c ", %0" :: "r"(v))
#define R32(a) (*(volatile u32 *)(a))
struct frame { u32 x[32], epc, status; u32 pad[2]; };
int guest_load(u32 addr, u32 *out, int insn); int guest_store(u32 addr, u32 val); void leave(void);

/* ---- the serial line ---- */
#define UREG(n) (*(UTYPE *)(UART + ((n) << USHIFT)))
#ifdef LOADER
void putch(int c); void puts_(const char *s); void hex(u32 v);
#include "load.c"
void putch(int c) { if (c == '\n') tx('\r'); tx(c); }
static void again(void);
int getch(void) { int c = rx(0); if (c == 0x1d) again(); return c; }
#else
void putch(int c) { if (c == '\n') putch('\r'); while (!(UREG(5) & 0x20)) ; UREG(0) = c; }
int getch(void) { return UREG(5) & 1 ? UREG(0) & 255 : -1; }
#endif
__attribute__((noinline)) void puts_(const char *s) { while (*s) putch(*s++); }
__attribute__((noinline)) void hex(u32 v) { for (int i = 28; i >= 0; i -= 4) putch("0123456789abcdef"[v >> i & 15]); }
static u64 now(void) { u32 h, l; do { h = R32(MTIME + 4); l = R32(MTIME); } while (h != R32(MTIME + 4)); return (u64)h << 32 | l; }

/* ---- give a trap to the kernel ---- */
static void to_kernel(struct frame *f, u32 cause, u32 val)
{
	u32 mpp = f->status >> 11 & 3, s = f->status;
	csrw(scause, cause); csrw(sepc, f->epc); csrw(stval, val);
	s = (s & ~0x100u) | (mpp == 1 ? 0x100 : 0);		/* SPP */
	s = (s & ~0x20u) | ((s & 2) << 4); s &= ~2u;		/* SPIE = SIE, SIE = 0 */
	f->status = (s & ~0x1800u) | 0x800; f->epc = csrr(stvec) & ~3u;
}
static void die(struct frame *f, u32 cause, u32 val)
{
	puts_("\nfirmware: stopped, cause "); hex(cause); puts_(" at "); hex(f->epc); puts_(" value "); hex(val); puts_(" status "); hex(f->status); puts_(" ra "); hex(f->x[1]); puts_(" sp "); hex(f->x[2]); putch('\n');
	for (;;) ;
}

/* ---- the atomic instructions: with the interrupts off nothing comes between on the only CPU ---- */
/* sc.w holds if the same code (its lr.w at most 64 bytes away, the same stack: no other thread, no signal handler) reserved the word and the word still has the value read then */
static u32 res_at = 1, res_val, res_pc, res_sp;
static u32 count[4];
static void atomic(struct frame *f, u32 w)
{
	u32 rd = w >> 7 & 31, a = f->x[w >> 15 & 31], b = f->x[w >> 20 & 31], op = w >> 27, m, n, c;
	if (a & 3) { to_kernel(f, op == 2 ? 4 : 6, a); return; }
	c = guest_load(a, &m, 0);
	if (c) { u32 v = csrr(mtval); if (op != 2 && (c == 13 || c == 5)) c += 2; to_kernel(f, c, v); return; }	/* (all but lr count as stores) */
	count[0]++;
	switch (op) {
	case 2: res_at = a; res_val = m; res_pc = f->epc; res_sp = f->x[2]; goto done;
	case 3: { int ok = res_at == a && res_val == m && f->epc - res_pc < 64 && res_sp == f->x[2]; res_at = 1; m = !ok; if (!ok) goto done; n = b; break; }
	case 0: n = m + b; break;
	case 1: n = b; break;
	case 4: n = m ^ b; break;
	case 8: n = m | b; break;
	case 12: n = m & b; break;
	case 16: n = (int)m < (int)b ? m : b; break;
	case 20: n = (int)m > (int)b ? m : b; break;
	case 24: n = m < b ? m : b; break;
	case 28: n = m > b ? m : b; break;
	default: to_kernel(f, 2, w); return;
	}
	c = guest_store(a, n); if (c) { to_kernel(f, c, csrr(mtval)); return; }
done:	if (rd) f->x[rd] = m;
	f->epc += 4;
}
static void illegal(struct frame *f, u32 val)
{
	u32 w = val;
	if (!w) { u32 c = guest_load(f->epc, &w, 1); if (c) { to_kernel(f, c == 13 ? 12 : c == 5 ? 1 : c, csrr(mtval)); return; } if ((w & 3) != 3) w &= 0xffff; }
	if ((w & 0x7f) == 0x6b && (w >> 12 & 7) == 2) { atomic(f, w); return; }
	if ((w & 0x7f) == 0x73 && (w >> 12 & 3)) {
		u32 csr = w >> 20, rd = w >> 7 & 31, v = 0;
		if (csr == 0xc01) v = (u32)now(); else if (csr == 0xc81) v = now() >> 32;
		else if (csr != 0x80b && csr != 0x80c) { to_kernel(f, 2, w); return; }		/* (the commands for the data cache: nothing to do where there is none) */
		if (rd) f->x[rd] = v;
		f->epc += 4; return;
	}
	to_kernel(f, 2, w);
}

/* ---- SBI ---- */
#ifdef LOADER
#define PUTC(c) tx(c)
#else
#define PUTC(c) do { while (!(UREG(5) & 0x20)) ; UREG(0) = (c) & 255; } while (0)
#endif
static u64 set;
static void cmp(u64 t) { set = t; R32(MTIMECMP + 4) = ~0u; R32(MTIMECMP) = (u32)t; R32(MTIMECMP + 4) = t >> 32; (void)R32(MTIMECMP + 4); csrs(mie, 0x80); }
/* the kernel's timer; and a watch: a kernel that has not taken its timer interrupt for WATCH ticks is stuck: say where, once */
#ifndef WATCH
#define WATCH (3u * BUS_HZ)
#endif
/* Ctrl-] typed on the console: back to the loader (what lies above the kernel's memory is still there: a new start takes seconds) */
void _start(void);
static void again(void) { csrw(mie, 0); csrw(satp, 0); __asm__ volatile("fence\n fence.i\n sfence.vma"); _start(); }
static u64 due; static int waits, told;
static void timer(u32 lo, u32 hi) { due = (u64)hi << 32 | lo; waits = 0; told = 0; csrc(mip, 0x20); cmp(due); }
static int peek, peeks; static u64 begun;
static void tick(struct frame *f)
{
	if (now() < set) return;		/* (the timer has not yet heard of its new time) */
	if (peek && now() - begun > 5u * BUS_HZ && peeks < 40) { peeks++; puts_("\npc "); hex(f->epc); puts_(" ra "); hex(f->x[1]); puts_(" sp "); hex(f->x[2]); puts_(" status "); hex(f->status); puts_(" scause "); hex(csrr(scause)); puts_(" stval "); hex(csrr(stval)); }
	if (!waits) { waits = 1; csrs(mip, 0x20); cmp(now() + WATCH); return; }		/* the time has come: the kernel's timer interrupt */
	if (due && !(csrr(sie) & 0x20)) { cmp(now() + WATCH); return; }		/* (it does not wait for one) */
#ifdef LOADER
	if (rx(0) == 0x1d) again();		/* (a stopped kernel does not read its console) */
#endif
	if (++told > 3) { told = 4; cmp(now() + WATCH / 3); return; }
	puts_("\nfirmware: the kernel does not take its timer: pc "); hex(f->epc); puts_(" status "); hex(f->status); puts_(" satp "); hex(csrr(satp)); puts_(" atomics "); hex(count[0]);
	for (int i = 1; i < 32; i++) { puts_(i & 7 ? " " : "\n "); hex(f->x[i]); } putch('\n'); cmp(now() + WATCH / 3);
}
static void sbi(struct frame *f)
{
	u32 *x = f->x, err = 0, val = 0; f->epc += 4;
	switch (x[17]) {
	case 0: timer(x[10], x[11]); x[10] = 0; return;
	case 1: PUTC(x[10]); x[10] = 0; return;
	case 2: x[10] = getch(); return;
	case 3: csrc(mip, 2); x[10] = 0; return;
	case 4: csrs(mip, 2); x[10] = 0; return;
	case 5: __asm__ volatile("fence.i"); x[10] = 0; return;
	case 6: case 7: __asm__ volatile("fence\n sfence.vma"); x[10] = 0; return;
	case 8: puts_("\nfirmware: the end\n"); goto stop;
	case 0x10: switch (x[16]) {
		case 0: val = 1 << 24; break; case 1: val = 0x7467; break; case 2: val = 1; break;
		case 3: val = x[10] <= 8 || x[10] == 0x10 || x[10] == 0x54494d45 || x[10] == 0x735049 || x[10] == 0x52464e43 || x[10] == 0x53525354; break;
		case 4: val = csrr(mvendorid); break; case 5: val = csrr(marchid); break; case 6: val = csrr(mimpid); break;
		case 0x74: val = count[x[10] & 3]; break;			/* (ours: how many atomic instructions so far) */
		default: err = -2; } break;
	case 0x54494d45: timer(x[10], x[11]); break;
	case 0x735049: csrs(mip, 2); break;
	case 0x52464e43: if (x[16] == 0) __asm__ volatile("fence.i"); else __asm__ volatile("fence\n sfence.vma"); break;
	case 0x53525354: puts_("\nfirmware: the end (reset "); hex(x[10]); puts_(")\n");
stop:
#ifdef QEMU_OFF
		R32(QEMU_OFF) = x[17] == 0x53525354 && x[10] ? 0x7777 : 0x5555;
#endif
		for (;;) ;
	default: err = -2;
	}
	x[10] = err; x[11] = val;
}

void trap(struct frame *f)
{
	u32 cause = csrr(mcause), val = csrr(mtval);
	if (cause == 0x80000007) { tick(f); return; }
	if ((f->status >> 11 & 3) == 3) die(f, cause, val);
	if (cause == 2) illegal(f, val);
	else if (cause == 9) sbi(f);
	else if (cause >> 31) die(f, cause, val);
	else to_kernel(f, cause, val);
}

#ifdef BOARD
/* In machine mode the addresses are physical, but the branch prediction still has the kernel's and the programs' virtual ones: fetching ahead there may ask places of the bus
 * where nobody answers, and the CPU waits for ever. What is done about it, in bits (a word that the loader's side may write before 'G'; SWITCHES if it is 0):
 * 1: 0x40000000-0xdfffffff is shut (locked: for machine mode too), the devices above are not for fetching; 2: no branch prediction at all; 4: no loads that do not wait; 8: leave the ILM and DLM on; 32: of the shut addresses the DLM's 64 KB stay open for data */
#define SW_AT 0x100ff000u
#ifndef SWITCHES
#define SWITCHES 1
#endif
static void guard(void)		/* 16: show where the timer interrupts hit, from 5 s after the start on, 40 times */
{
	u32 w = R32(SW_AT + 4) == 0x53574954 ? R32(SW_AT) : SWITCHES;
	/* the CPU's own fast memories (ILM at 0xa0000000, DLM at 0xa0200000) catch these addresses before the page tables do: the kernel keeps out of there (VMALLOC_START). Writing 0 here is a try only: the bits stay 1 on this chip. */
	if (!(w & 8)) { csrw(0x7c0, 0); csrw(0x7c1, 0); __asm__ volatile("fence\n fence.i"); }
	if (w & 1) {
		csrw(pmpaddr4, ~0u); csrw(pmpcfg1, 0x1f); csrw(pmpcfg0, 0);
		if (w & 32) { csrw(pmpaddr5, ~0u); csrw(pmpaddr4, 0x3bffffffu); csrw(pmpcfg1, 0x1f9b); csrw(pmpaddr3, 0x33ffffffu); csrw(pmpaddr2, 0x27ffffffu); csrw(pmpaddr1, 0x17ffffffu); csrw(pmpaddr0, 0x28081fffu); csrw(pmpcfg0, 0x9898989bu); } else {
		csrw(pmpaddr0, 0x17ffffffu); csrw(pmpaddr1, 0x27ffffffu); csrw(pmpaddr2, 0x33ffffffu); csrw(pmpaddr3, 0x3bffffffu); csrw(pmpcfg0, 0x9b989898u); }
	}
	if (w & 2) csrc(0x7d0, 8); else csrs(0x7d0, 8);
	peek = w >> 4 & 1;
	if (w & 4) csrc(0x7d0, 0x100);
	puts_("switches "); hex(w); puts_(" pmp "); hex(csrr(pmpcfg0)); putch(' '); hex(csrr(pmpcfg1)); puts_(" mmisc "); hex(csrr(0x7d0)); puts_(" cache "); hex(csrr(0x7ca)); puts_(" ilm "); hex(csrr(0x7c0)); puts_(" dlm "); hex(csrr(0x7c1)); putch('\n');
}
#endif
void fw_main(u32 hart, u32 dtb)
{
	u32 kernel = KERNEL; static struct frame f;
#ifdef LOADER
	uart_init();
#endif
	csrw(pmpaddr0, ~0u); csrw(pmpcfg0, 0x1f);
	puts_("\ntiny-gpu firmware, Linux for one CPU without atomic instructions\nmisa "); hex(csrr(misa)); puts_(" marchid "); hex(csrr(marchid)); putch('\n');
#ifdef LOADER
	load(&kernel, &dtb);
#endif
#ifdef BOARD
#ifdef LOADER
	sh_give(dtb);
#endif
	guard();
#endif
	csrw(medeleg, 0xb1fb);		/* to the kernel: page faults, break points, calls of programs, access faults; not: illegal instructions (2), calls of the kernel (9) */
	csrw(mideleg, 0x222); csrw(mcounteren, ~0u); csrw(scounteren, ~0u); csrw(satp, 0);
	csrw(mie, 0); begun = now(); peeks = 0; waits = 1; due = 0; cmp(now() + WATCH);		/* (the watch from the start) */
	f.x[10] = 0; f.x[11] = dtb; f.epc = kernel; f.status = (csrr(mstatus) & ~0x1888u) | 0x800;	/* supervisor, interrupts off */
	csrw(sie, 0); puts_("to the kernel at "); hex(kernel); puts_(", device tree "); hex(dtb); putch('\n');
	__asm__ volatile("fence\n fence.i\n mv sp, %0\n j leave" :: "r"(&f));
	(void)hart;
}
