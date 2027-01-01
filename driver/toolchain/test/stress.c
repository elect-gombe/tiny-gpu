/* threads, a mutex and signals over atomic operations: is anything lost? static, also as /init */
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#ifndef N
#define N 100000
#endif
enum { T = 4 };
static _Atomic uint32_t add_, sub_ = 7, or_, xor_, cas, big, swaps, sigs, got; static _Atomic uint8_t b[4]; static _Atomic int32_t mx; static uint32_t under; static pthread_mutex_t m = PTHREAD_MUTEX_INITIALIZER; static _Atomic uint32_t box = 1;
static void on(int s) { (void)s; atomic_fetch_add(&add_, 1); atomic_fetch_sub_explicit(&sub_, 1, memory_order_relaxed); atomic_fetch_add(&b[1], 1); atomic_fetch_xor(&xor_, 0); uint32_t e = cas; while (!atomic_compare_exchange_weak(&cas, &e, e + 1)) ; sigs++; }
static void *run(void *p)
{
	int id = (long)p;

	for (int i = 0; i < N; i++) {
		uint32_t e = cas, o; atomic_fetch_add_explicit(&add_, 1, memory_order_relaxed); atomic_fetch_sub(&sub_, 1);
		while (!atomic_compare_exchange_weak(&cas, &e, e + 1)) ;
		atomic_fetch_add(&b[id & 3], 1); o = atomic_fetch_xor(&xor_, 1u << id); if ((o >> id & 1) != (i & 1)) atomic_fetch_add(&big, 1);
		o = 1u << id; if (i & 1 ? !(atomic_fetch_and(&or_, ~o) & o) : (atomic_fetch_or(&or_, o) & o) != 0) atomic_fetch_add(&big, 1);
		if (!(i & 7)) { pthread_mutex_lock(&m); under++; pthread_mutex_unlock(&m); }
		if ((o = atomic_exchange(&box, 0))) { swaps += o; atomic_exchange(&box, o); got++; }
	}
	return 0;
}
int main(void)
{
	pthread_t t[T]; struct sigaction s = { .sa_handler = on, .sa_flags = SA_RESTART }; struct itimerval v = { { 0, 3000 }, { 0, 3000 } }, z = { { 0, 0 }, { 0, 0 } }; int bad = 0; struct timespec a, c;

	setvbuf(stdout, 0, _IONBF, 0); sigaction(SIGALRM, &s, 0); clock_gettime(CLOCK_MONOTONIC, &a); setitimer(ITIMER_REAL, &v, 0);
	for (long k = 0; k < T; k++) pthread_create(t + k, 0, run, (void *)k);
	for (int k = 0; k < T; k++) pthread_join(t[k], 0);
	setitimer(ITIMER_REAL, &z, 0); clock_gettime(CLOCK_MONOTONIC, &c); uint32_t g = sigs, n = T * N;
#define E(x, y) if ((uint32_t)(x) != (uint32_t)(y)) bad++, printf("  " #x " %u, not %u\n", (unsigned)(x), (unsigned)(y));
	E(add_, n + g) E(sub_, 7 - n - g) E(cas, n + g) E(b[0], (uint8_t)N) E(b[1], (uint8_t)(N + g)) E(b[2], (uint8_t)N) E(big, 0) E(under, T * ((N + 7) / 8)) E(box, 1) E(xor_, N & 1 ? 15 : 0)
	printf("STRESS: %s, %u signals, %.1f s\n", bad ? "LOST" : "right", (unsigned)g, c.tv_sec - a.tv_sec + (c.tv_nsec - a.tv_nsec) / 1e9);
	if (getpid() == 1) { sync(); reboot(RB_POWER_OFF); for (;;) pause(); }
	return bad;
}
