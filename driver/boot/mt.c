/* mt SECONDS SEED (build: gcc -O2 -static, then noatomic.py -n): the CPU's memory: random stores of 1, 2, 4, 8 bytes and copies, done to two areas that lie differently in the caches, then compared; walks that hit the same sets; and the speeds */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
enum { M = 4 << 20 };
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static uint32_t rn(uint32_t *s) { uint32_t x = *s; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return *s = x; }
static void work(volatile uint8_t *b, uint32_t s, int n)
{
	uint32_t near = 0;
	for (int i = 0; i < n; i++) {
		uint32_t r = rn(&s), a = r % M, v = rn(&s); if (r >> 30) a = (near + (r >> 8 & 4095)) % M; else near = a;
		if ((r >> 27 & 7) == 7) a = (a & 0x3FFF) | ((r >> 4 & 255) << 14);       /* the same sets again and again */
		switch (v >> 29) {
		case 0: b[a] = v; break;
		case 1: *(volatile uint16_t *)(b + (a & ~1)) = v; break;
		case 2: *(volatile uint64_t *)(b + (a & ~7)) = v * 0x100000001ull; break;
		case 3: { uint32_t l = v & 2047, q = rn(&s) % (M - 4096); if (a > M - 4096) a = M - 4096; memmove((uint8_t *)b + a, (uint8_t *)b + q, l); break; }
		case 4: *(volatile uint32_t *)(b + (a & ~3)) += *(volatile uint32_t *)(b + ((a + v) % M & ~3)); break;
		default: *(volatile uint32_t *)(b + (a & ~3)) = v;
		}
	}
}
int main(int n, char **a)
{
	const double end = now() + (n > 1 ? atof(a[1]) : 20); uint32_t seed = n > 2 ? strtoul(a[2], 0, 0) : 1, r = seed * 2654435761u | 1; uint8_t *x = malloc(3 * M + 65536), *A = (uint8_t *)(((uintptr_t)x + 4095) & ~4095ul), *B = A + M + 5 * 4096 + 1024, *C = B + M; int rounds = 0, bad = 0;
	memset(x, 7, 3 * M + 65536); uint32_t k = r; for (int i = 0; i < M / 4; i++) ((uint32_t *)A)[i] = rn(&k); k = r; for (int i = M / 4 - 1; i >= 0; i--) ((uint32_t *)B)[i] = 0; for (int i = 0; i < M / 4; i++) ((uint32_t *)B)[i] = rn(&k);
	while (now() < end) {
		uint32_t s = rn(&r) | 1; work(A, s, 30000); work(B, s, 30000); int w = 0; for (int i = 0; i < M / 4; i++) if (((uint32_t *)A)[i] != ((uint32_t *)B)[i]) { if (!w++) printf("round %d: word %x: %08x, %08x\n", rounds, i, ((uint32_t *)A)[i], ((uint32_t *)B)[i]); }
		if (w) { bad++; printf("  %d words unlike\n", w); memcpy(B, A, M); } rounds++;
	}
	double best[4] = { 0 }; for (int i = 0; i < 5; i++) { double t = now(), v; memcpy(C, A, M - 65536); v = (M - 65536) / (now() - t) / 1e6; if (v > best[0]) best[0] = v; if (memcmp(C, A, M - 65536)) bad++, puts("copy unlike"); t = now(); memset(C, i, M - 65536); v = (M - 65536) / (now() - t) / 1e6; if (v > best[1]) best[1] = v; t = now(); uint32_t z = 0; for (int j = 0; j < M / 4; j++) z += ((volatile uint32_t *)A)[j]; v = M / (now() - t) / 1e6; if (v > best[2]) best[2] = v; t = now(); uint32_t q = 1; for (int j = 0; j < 100000; j++) q = ((volatile uint32_t *)A)[(q * 2654435761u + j) % (M / 4)]; v = (now() - t) * 1e4; if (!best[3] || v < best[3]) best[3] = v; (void)z; }
	printf("mt: seed %u, %d rounds, %d wrong; copy %.1f MB/s, fill %.1f, read %.1f, a random word %.0f ns\n", seed, rounds, bad, best[0], best[1], best[2], best[3]); return bad != 0;
}
