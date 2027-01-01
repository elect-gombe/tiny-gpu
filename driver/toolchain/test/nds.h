/* the main program for gen.py: both kinds of each function with the same numbers. Where the CPU lacks Andes' instructions (QEMU) a signal handler does them, by their definition */
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ucontext.h>
uint32_t t[64]; extern f *const list0[], *const list1[]; static long soft;
static void ill(int n, siginfo_t *i, void *c)
{
	unsigned long *x = ((ucontext_t *)c)->uc_mcontext.__gregs; uint32_t w, a, b, r, m, l, k; (void)n; (void)i;

	memcpy(&w, (void *)x[0], 4); a = w >> 15 & 31 ? x[w >> 15 & 31] : 0; b = w >> 20 & 31 ? x[w >> 20 & 31] : 0; m = w >> 26; l = w >> 20 & 63; k = w >> 12 & 7; if ((w & 0x7f) != 0x5b) abort();
	if (k == 0 && w >> 25 >= 5 && w >> 25 <= 7) r = a + (b << ((w >> 25) - 4));
	else if (k == 2 || k == 3) {
		if (m > 31 || l > 31) abort();
		if (m == 0) { r = (a & 1) << l; if (k == 3 && a & 1) r = ~0u << l; }				/* one bit, to place l */
		else if (m >= l) { r = a << (31 - m); r = k == 3 ? (uint32_t)((int32_t)r >> (31 - m + l)) : r >> (31 - m + l); }	/* bits m .. l, to the right */
		else { r = a << (31 - (l - m)); r = k == 3 ? (uint32_t)((int32_t)r >> (31 - l + m)) : r >> (31 - l + m); r <<= m; }	/* bits l - m .. 0, to place m */
	} else abort();
	if (w >> 7 & 31) x[w >> 7 & 31] = r;
	x[0] += 4; soft++;
}
int main(int argc, char **argv)
{
	struct sigaction s = { .sa_sigaction = ill, .sa_flags = SA_SIGINFO }; int R = argc > 1 ? atoi(argv[1]) : 300, bad = 0; uint32_t sum = 0; sigaction(SIGILL, &s, 0);

	for (int k = 0; k < N; k++) for (int j = 0; j < R; j++) {
		uint32_t a = rand() * 2u ^ rand(), b = j & 3 ? rand() * 3u : rand() & 127, c = rand() * 5u >> (j & 31), t0[64], t1[64], r0, r1;

		for (int i = 0; i < 64; i++) t0[i] = rand() * 2u ^ rand();
		memcpy(t, t0, sizeof t); r0 = list0[k](a, b, c); memcpy(t1, t, sizeof t); memcpy(t, t0, sizeof t); r1 = list1[k](a, b, c); sum = sum * 31 + r0;
		if (r0 != r1 || memcmp(t, t1, sizeof t)) { if (bad++ < 5) printf("function %d (%x, %x, %x): %x, with Andes' instructions %x\n", k, a, b, c, r0, r1); }
	}
	printf("%d functions, %d numbers each: %d wrong, sum %08x, by the handler %ld\n", N, R, bad, sum, soft); return !!bad;
}
