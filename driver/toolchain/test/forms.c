/* every form of every amo against the arithmetic; lr/sc by gcc's builtins */
#include <stdio.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <stdint.h>
#include <signal.h>
#include <ucontext.h>
typedef uint32_t u;
#define X(op, F) \
static u op##_n(u *p, u v, u *o) { u r; __asm__ volatile("amo" #op ".w.aqrl %0, %2, (%1)" : "=&r"(r) : "r"(p), "r"(v) : "memory"); *o = r; return 1; } \
static u op##_s(u *p, u v, u *o) { __asm__ volatile("amo" #op ".w %0, %0, 0(%1)" : "+r"(v) : "r"(p) : "memory"); *o = v; return 1; } \
static u op##_a(u *p, u v, u *o) { u r; __asm__ volatile("amo" #op ".w.rl %0, %2, (%0)" : "=&r"(r) : "0"(p), "r"(v) : "memory"); *o = r; return 1; } \
static u op##_z(u *p, u v, u *o) { __asm__ volatile("amo" #op ".w.aq zero, %1, (%0)" : : "r"(p), "r"(v) : "memory"); return 0; } \
static u op##_c(u a, u v) { return F; }
X(swap, v) X(add, a + v) X(xor, a ^ v) X(and, a & v) X(or, a | v) X(min, (int)a < (int)v ? a : v) X(max, (int)a > (int)v ? a : v) X(minu, a < v ? a : v) X(maxu, a > v ? a : v)
static int bad;
static void one(const char *n, u (*f)(u *, u, u *), u (*c)(u, u)) { for (int k = 0; k < 2000; k++) { u a = rand() * 3u, v = k & 7 ? rand() * 5u : a, m[3] = { 1, a, 2 }, o = a; if (f(m + 1, v, &o) && o != a) bad++, printf("%s: old %x not %x\n", n, o, a); if (m[1] != c(a, v) || m[0] != 1 || m[2] != 2) bad++, printf("%s: %x %x -> %x\n", n, a, v, m[1]); if (bad > 20) exit(1); } }
#define Y(op) one(#op " n", op##_n, op##_c); one(#op " s", op##_s, op##_c); one(#op " a", op##_a, op##_c); one(#op " z", op##_z, op##_c);
static int traps;
static void ill(int n, siginfo_t *i, void *c)		/* what the firmware does with 0x6b */
{
	unsigned long *x = ((ucontext_t *)c)->uc_mcontext.__gregs; u w = *(u *)x[0], a, v, r, *p; (void)n; (void)i;
	if ((w & 0x7f) != 0x6b) abort();
	p = (u *)x[w >> 15 & 31]; v = w >> 20 & 31 ? x[w >> 20 & 31] : 0; a = *p; traps++;
	switch (w >> 27) { case 0: r = a + v; break; case 1: r = v; break; case 4: r = a ^ v; break; case 8: r = a | v; break; case 12: r = a & v; break; case 16: r = min_c(a, v); break; case 20: r = max_c(a, v); break; case 24: r = minu_c(a, v); break; case 28: r = maxu_c(a, v); break; default: abort(); }
	*p = r; if (w >> 7 & 31) x[w >> 7 & 31] = a; x[0] += 4;
}
int main(void)
{
	struct sigaction s = { .sa_sigaction = ill, .sa_flags = SA_SIGINFO }; sigaction(SIGILL, &s, 0);
	Y(swap) Y(add) Y(xor) Y(and) Y(or) Y(min) Y(max) Y(minu) Y(maxu)
	_Atomic uint8_t b[4] = { 1, 2, 3, 4 }; _Atomic uint16_t h[2] = { 100, 200 }; _Atomic u w = 5;
	for (int i = 0; i < 4; i++) { uint8_t e = i + 1; if (!atomic_compare_exchange_strong(&b[i], &e, i + 10)) bad++; e = 99; if (atomic_compare_exchange_strong(&b[i], &e, 7) || e != i + 10) bad++; if (atomic_exchange(&b[i], i) != i + 10) bad++; if (atomic_fetch_add(&b[i], 250) != i) bad++; if (b[i] != (uint8_t)(i + 250)) bad++; if (atomic_fetch_and(&b[i], 0xf0) != (uint8_t)(i + 250)) bad++; }
	if (atomic_fetch_sub(&h[1], 1) != 200 || h[1] != 199 || h[0] != 100) bad++;
	u e = 5; if (!atomic_compare_exchange_weak(&w, &e, 6) || w != 6) bad++; e = 5; if (atomic_compare_exchange_strong(&w, &e, 9) || e != 6) bad++; if (atomic_fetch_xor(&w, 3) != 6 || w != 5) bad++;
	atomic_thread_fence(memory_order_seq_cst); atomic_store(&w, 3); if (w != 3) bad++;
	printf("bad %d, by the firmware %d\n", bad, traps); return !!bad;
}
