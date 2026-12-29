/* What rv_pipe.sv's floats (FPU=1 mk.sh) do not have as instructions: division and square root, by multiplications. The compiler calls the first two by itself for a / b and sqrtf(a).
   About the last two bits may be off. No infinities or zeros behind the line of a fraction. */
#ifndef FMATH_H
#define FMATH_H
#ifdef __cplusplus
extern "C" {
#endif
typedef union { float f; unsigned u; } fbits;
static inline float recip(float a) { fbits x; x.f = a; x.u = 0x7EF311C7u - (x.u & 0x7FFFFFFF) | x.u & 0x80000000u; for (int i = 0; i < 3; i++) x.f += x.f * (1.f - a * x.f); return x.f; }
/* 1 / sqrt(a), a > 0; n = 2: right to 5 digits or so */
static inline float rsqrt(float a, int n) { fbits x; x.f = a; x.u = 0x5F3759DFu - (x.u >> 1); float h = .5f * a; for (int i = 0; i < n; i++) x.f *= 1.5f - h * x.f * x.f; return x.f; }
__attribute__((weak, noinline)) float __divsf3(float a, float b) { float r = recip(b), q = a * r; return q + r * (a - b * q); }
__attribute__((weak, noinline)) float sqrtf(float a) { return a > 0.f ? a * rsqrt(a, 3) : 0.f; }
#ifdef __cplusplus
}
#endif
#endif
