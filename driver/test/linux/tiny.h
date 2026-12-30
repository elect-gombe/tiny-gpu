/* SPDX-License-Identifier: MIT */
/* What nolibc (the kernel's tools/include/nolibc, included first) does not have on 32-bit RISC-V, and a little mathematics */
#ifndef TINY_H
#define TINY_H
#ifndef offsetof
#define offsetof(t, m) __builtin_offsetof(t, m)
#endif
static inline char *strcat(char *d, const char *s) { strcpy(d + strlen(d), s); return d; }
#define M_PI 3.14159265358979323846
static inline float fabsf(float x) { return __builtin_fabsf(x); }
static inline double fabs(double x) { return __builtin_fabs(x); }
static inline float fminf(float a, float b) { return a < b ? a : b; }
static inline float fmaxf(float a, float b) { return a > b ? a : b; }
static inline double fmin(double a, double b) { return a < b ? a : b; }
static inline double fmax(double a, double b) { return a > b ? a : b; }
static inline long lrintf(float x) { long r; __asm__("fcvt.w.s %0, %1, rne" : "=r"(r) : "f"(x)); return r; }
static inline float log2f(float x) { union { float f; uint32_t u; } v = { x }; int e = (int)(v.u >> 23) - 127; double m, y, s = 0, p; v.u = (v.u & 0x7fffff) | 0x3f800000; m = v.f; y = (m - 1) / (m + 1); p = y; for (int k = 1; k < 40; k += 2) s += p / k, p *= y * y; return e + 2 * s * 1.4426950408889634; }
static inline double sin(double x) { double s = 0, p; int k = (int)(x / (2 * M_PI) + (x < 0 ? -.5 : .5)); x -= k * 2 * M_PI; p = x; for (int j = 1; j < 34; j += 2) s += p, p *= -x * x / ((j + 1) * (j + 2)); return s; }
static inline double cos(double x) { double s = 0, p = 1; int k = (int)(x / (2 * M_PI) + (x < 0 ? -.5 : .5)); x -= k * 2 * M_PI; for (int j = 0; j < 34; j += 2) s += p, p *= -x * x / ((j + 1) * (j + 2)); return s; }
static inline int abs(int x) { return x < 0 ? -x : x; }

struct ts64 { long long s, n; };
static inline long long now_us(void) { struct ts64 t; my_syscall2(__NR_clock_gettime64, 1, &t); return t.s * 1000000 + (uint32_t)t.n / 1000u; }
static inline void nap_us(uint32_t us) { struct ts64 t = { us / 1000000, us % 1000000 * 1000 }; my_syscall4(__NR_clock_nanosleep_time64, 1, 0, &t, 0); }
/* waits for a child (0: any) -> its exit code, 1000 + signal, or -1 */
static inline int child(int pid) { int i[32] = { 0 }; if (my_syscall5(__NR_waitid, pid ? 1 : 0, pid, i, 4, 0) < 0) return -1; return i[2] == 1 ? i[5] : 1000 + i[5]; }
#endif
