// What the C++ that tools/shc/tocpp.py writes uses: vectors, memory, GLSL.std.450. For a core with 32-bit integers.
// Everything here is ordinary instructions: no unit of the circuit for sin, sqrt, division, filtering.
#pragma once
typedef unsigned int uint;
typedef unsigned long long u64;
#define INL inline __attribute__((always_inline))
#define AS(n) __attribute__((address_space(n)))
#define PURE __attribute__((const, nothrow))
extern "C" {
PURE uint __tg_sr(int k);                                       // special registers: sr.py's order (core32.SR)
PURE float __tg_srf(int k);
PURE uint __tg_c(uint byte);                                    // the constant memory: push constants, descriptors
PURE float __tg_cf(uint byte);
PURE uint __tg_t(int k);                                        // the triangle's constants, 32-bit words
PURE float __tg_tf(int k);
PURE uint __tg_u(uint a);                                       // global memory that no shader writes: uniform buffers, vertices
PURE float __tg_uf(uint a);
PURE uint __tg_mulhu(uint a, uint b);
PURE int __tg_mulhs(int a, int b);
PURE int __tg_floors(float a);                                  // the same for a number below 2^16 (138K: 6 instructions, not 20)
PURE int __tg_floor(float a);                                   // to an integer, down
PURE uint __tg_texel(int x, int y, uint d);                     // texel of the image whose descriptor is at byte d of the constant memory: 32 bits
__attribute__((const, nothrow, convergent)) float __tg_quad(float a, int k);   // the value in another thread of the quad: 0 left, 1 right, 2 upper, 3 lower
__attribute__((convergent, nothrow)) void __tg_barrier();
__attribute__((nothrow)) void __tg_kill();                      // from here on this thread writes nothing
__attribute__((nothrow)) void __tg_emit(uint c, float z);
// what only the 138K form uses (TG_138K)
__attribute__((nothrow)) void __tg_killif(uint c);              // the same where c is not 0
PURE float __tg_nearf(float a);                                 // the nearest whole number (either of two at a tie), below 2^16
PURE int __tg_near(float a, int s);                             // the same as an integer << s
PURE int __tg_wrap(int a, int n);                               // a < 0 ? a + n : a
PURE int __tg_short(float a);                                   // a number in 0 .. 32767, cut to an integer
PURE uint __tg_sat(float a, float k, float c);                  // a * k + c, cut to an integer that stops at -32768 and 32767: its low 16 bits
PURE bool __tg_before(uint a, uint b);                           // a < b, both in 0 .. 32767
PURE uint __tg_tex(uint u, uint v);                              // the core's TEX: the 16-bit texel at u >> 8, v >> 8 of the raster unit's 256 x 256 texture
PURE float __tg_chan(uint t, int i);                            // channel i (0: red) of a 5-6-5 texel, 0 .. 1
PURE uint __tg_pack(float r, float g, float b);                 // a 5-6-5 colour
PURE uint __tg_place(float a, float k);                          // a * k texels, less half a one, as TEX.L wants it: 16ths of a texel << 4, any |a * k| below 4096 texels
PURE uint __tg_fix(float a, float k, float c);                   // the nearest whole number to a * k + c, its low 16 bits (above them: anything); |a * k + c| below 2^16
PURE uint __tg_texl(uint u, uint v);                             // the core's TEX.L: four 16-bit texels of the raster unit's texture around the place, blended: 5-6-5
PURE uint __tg_texlf(float u, float v);                         // TG_TEXLF, the core's TEX.LF: the same at u, v where 1.0 is the texture's whole side (a power of two); it wraps by itself, however far out
PURE uint __tg_tx(uint a);                                      // the texel at an address in 16-bit words
}
enum { SR_WGX, SR_WGY, SR_WGZ, SR_LIDX, SR_VERTEX, SR_INSTANCE, SR_VOUT, SR_PX, SR_PY, SR_FRONT, SR_HELPER, SR_DX, SR_DY, SR_PCX, SR_PCY };

template <class T, class U> INL T cast(U x) { return __builtin_bit_cast(T, x); }
template <class T, int N> struct vec { T v[N]; };
template <int R, int C> struct mat { vec<float, R> v[C]; };
template <class T, int N> struct arr { T v[N]; };
#define FOR(i, n) _Pragma("unroll") for (int i = 0; i < (n); i++)

template <class T> struct el { typedef T t; static const int n = 1; };
template <class T, int N> struct el<vec<T, N>> { typedef T t; static const int n = N; };
template <class T> INL T& at(T& x, int) { return x; }
template <class T, int N> INL T& at(vec<T, N>& x, int i) { return x.v[i]; }
template <class T> INL T get(const T& x, int) { return x; }
template <class T, int N> INL T get(const vec<T, N>& x, int i) { return x.v[i]; }
template <class T, class R> struct like { typedef R t; };       // the shape of T with elements R
template <class T, int N, class R> struct like<vec<T, N>, R> { typedef vec<R, N> t; };
template <class R, class F, class A> INL typename like<A, R>::t map(F f, const A& a) { typename like<A, R>::t r; FOR(i, el<A>::n) at(r, i) = f(get(a, i)); return r; }
template <class R, class F, class A, class B> INL typename like<A, R>::t map(F f, const A& a, const B& b) { typename like<A, R>::t r; FOR(i, el<A>::n) at(r, i) = f(get(a, i), get(b, i)); return r; }
template <class R, class F, class A, class B, class C> INL typename like<A, R>::t map(F f, const A& a, const B& b, const C& c) { typename like<A, R>::t r; FOR(i, el<A>::n) at(r, i) = f(get(a, i), get(b, i), get(c, i)); return r; }

// ---- memory. Space 1: global, 3: shared by the work group, 2: global and read only, 4: constant
template <int S> struct space {
    typedef AS(S) char* p;
    template <class T> static INL T ld(p a) { return *(const AS(S) T*)a; }
    template <class T> static INL void st(p a, T v) { *(AS(S) T*)a = v; }
};
template <> struct space<2> { typedef uint p; template <class T> static INL T ld(uint a); };
template <> INL uint space<2>::ld<uint>(uint a) { return __tg_u(a); }
template <> INL float space<2>::ld<float>(uint a) { return __tg_uf(a); }
template <> struct space<4> { typedef uint p; template <class T> static INL T ld(uint a); };
template <> INL uint space<4>::ld<uint>(uint a) { return __tg_c(a); }
template <> INL float space<4>::ld<float>(uint a) { return __tg_cf(a); }
template <int S> INL uint a_add(typename space<S>::p a, uint v) { return __atomic_fetch_add((AS(S) uint*)a, v, __ATOMIC_RELAXED); }
template <int S> INL uint a_and(typename space<S>::p a, uint v) { return __atomic_fetch_and((AS(S) uint*)a, v, __ATOMIC_RELAXED); }
template <int S> INL uint a_or(typename space<S>::p a, uint v) { return __atomic_fetch_or((AS(S) uint*)a, v, __ATOMIC_RELAXED); }
template <int S> INL uint a_xor(typename space<S>::p a, uint v) { return __atomic_fetch_xor((AS(S) uint*)a, v, __ATOMIC_RELAXED); }
template <int S> INL uint a_smin(typename space<S>::p a, uint v) { return __atomic_fetch_min((AS(S) int*)a, (int)v, __ATOMIC_RELAXED); }
template <int S> INL uint a_smax(typename space<S>::p a, uint v) { return __atomic_fetch_max((AS(S) int*)a, (int)v, __ATOMIC_RELAXED); }
template <int S> INL uint a_umin(typename space<S>::p a, uint v) { return __atomic_fetch_min((AS(S) uint*)a, v, __ATOMIC_RELAXED); }
template <int S> INL uint a_umax(typename space<S>::p a, uint v) { return __atomic_fetch_max((AS(S) uint*)a, v, __ATOMIC_RELAXED); }
template <int S> INL uint a_swap(typename space<S>::p a, uint v) { return __atomic_exchange_n((AS(S) uint*)a, v, __ATOMIC_RELAXED); }
template <int S> INL uint a_cas(typename space<S>::p a, uint v, uint cmp) { __atomic_compare_exchange_n((AS(S) uint*)a, &cmp, v, false, __ATOMIC_RELAXED, __ATOMIC_RELAXED); return cmp; }

// ---- numbers
#define ALLCONST(a, b) (__builtin_constant_p(a) && __builtin_constant_p(b))
INL uint mulhu(uint a, uint b) { return ALLCONST(a, b) ? (uint)((u64)a * b >> 32) : __tg_mulhu(a, b); }
INL int mulhs(int a, int b) { return ALLCONST(a, b) ? (int)((long long)a * b >> 32) : __tg_mulhs(a, b); }
INL float rcp(float a) { return 1.0f / a; }
INL float fabs(float a) { return __builtin_fabsf(a); }
INL float fmin(float a, float b) { return __builtin_fminf(a, b); }
INL float fmax(float a, float b) { return __builtin_fmaxf(a, b); }
INL float clamp(float x, float a, float b) { return fmin(fmax(x, a), b); }
INL int ifloor(float a) { return __builtin_constant_p(a) ? (int)a - (a < (float)(int)a) : __tg_floor(a); }
INL bool whole(float a) { return !(fabs(a) < 8388608.0f); }     // no digits after the point
INL int ifloors(float a) { return __builtin_constant_p(a) ? ifloor(a) : __tg_floors(a); }
INL float floor(float a) { return whole(a) ? a : (float)ifloor(a); }
INL float ceil(float a) { return -floor(-a); }
INL float trunc(float a) { return whole(a) ? a : (float)(int)a; }
INL float fract(float a) { return a - floor(a); }
INL float roundeven(float a) { int i = ifloor(a); float d = a - (float)i; return whole(a) ? a : (float)(i + (d > .5f || (d == .5f && i & 1))); }
INL float neg(float a) { return -a; }
INL float fdiv(float a, float b) { return a * rcp(b); }
INL float fmod(float a, float b) { return a - b * floor(a * rcp(b)); }
INL float frem(float a, float b) { return a - b * trunc(a * rcp(b)); }
INL float fsign(float a) { return a > 0 ? 1.f : a < 0 ? -1.f : 0.f; }
INL float ldexp2(float a, int e) { return a * cast<float>((uint)(e + 127) << 23); }

// a / b by the reciprocal: right for every a and b != 0 (also with 18-bit fractions of the FPU: the step is taken twice)
struct qr { uint q, r; };
INL qr udivrem(uint a, uint b) {
    if (ALLCONST(a, b) && b) return {a / b, a % b};
    if (__builtin_constant_p(b) && b && !(b & (b - 1))) { int s = __builtin_ctz(b); return {a >> s, a & (b - 1)}; }
    uint z = (uint)(rcp((float)b) * 4294898000.f);              // a little less than 2^32 / b
    z += mulhu(z, 0u - b * z); z += mulhu(z, 0u - b * z);
    uint q = mulhu(a, z), r = a - q * b;
    bool c = r >= b; q += c; r = c ? r - b : r;
    c = r >= b; q += c; r = c ? r - b : r;
    return {q, r};
}
INL uint udiv(uint a, uint b) { return udivrem(a, b).q; }
INL uint umod(uint a, uint b) { return udivrem(a, b).r; }
INL uint uabs(uint a) { return (int)a < 0 ? 0u - a : a; }
INL uint sdiv(uint a, uint b) { uint s = (uint)((int)(a ^ b) >> 31); return (udiv(uabs(a), uabs(b)) ^ s) - s; }
INL uint srem(uint a, uint b) { uint s = (uint)((int)a >> 31); return (umod(uabs(a), uabs(b)) ^ s) - s; }                    // the sign of a
INL uint smod(uint a, uint b) { uint r = srem(a, b); return r != 0 && (int)(r ^ b) < 0 ? r + b : r; }                         // the sign of b

INL float invsqrt(float x) {                                    // Newton from the well-known first guess
    float y = cast<float>(0x5f375a86u - (cast<uint>(x) >> 1)), h = x * .5f;
#ifdef TG_138K
    FOR(i, 2) y = y * (1.5f - h * y * y);                       // (3e-2, 2e-3, 5e-6 off: a number of 18 bits has no more)
#else
    FOR(i, 3) y = y * (1.5f - h * y * y);
#endif
    return x == 0 ? cast<float>(0x7f800000u) : y;
}
INL float sqrt(float x) { float y = invsqrt(x), s = x * y; return x == 0 ? 0.f : s; }
INL float sinpoly(float r, uint odd) {                          // sin of r in -pi/2 .. pi/2, negative if odd & 1
    float s = r * r, p = (((2.60521017e-06f * s - .000198090689f) * s + .00833305098f) * s - .16666658f) * s * r + r;
    return cast<float>(cast<uint>(p) ^ odd << 31);
}
INL float sin(float x) { int k = ifloors(x * .318309886f + .5f); float f = (float)k; return sinpoly((x - f * 3.140625f) - f * 9.67653589793e-4f, (uint)k); }
INL float cos(float x) { int k = ifloors(x * .318309886f); float f = (float)k + .5f; return sinpoly((x - f * 3.140625f) - f * 9.67653589793e-4f, (uint)k + 1); }
INL float tan(float x) { return sin(x) * rcp(cos(x)); }
INL float exp2(float x) {
    float c = clamp(x, -127.f, 128.f); int i = ifloors(c + .5f), h = i >> 1; float f = c - (float)i;      // (2^i in two factors: 2^128 is infinity)
    float p = (((((.000154780087f * f + .00134004317f) * f + .00961799457f) * f + .0555032722f) * f + .240226515f) * f + .693147207f) * f + 1.f;
    return x < -126.f ? 0.f : p * cast<float>((uint)(h + 127) << 23) * cast<float>((uint)(i - h + 127) << 23);
}
INL float log2(float x) {
    uint b = cast<uint>(x); int e = (int)(b - 0x3f3504f3u) >> 23;
    float m = cast<float>(b - ((uint)e << 23)), s = (m - 1.f) * rcp(m + 1.f), t = s * s;
    float r = (((.431754728f * t + .576713598f) * t + .961798856f) * t + 2.88539008f) * s + (float)e;
    return x == 0 ? cast<float>(0xff800000u) : r;
}
INL float exp(float x) { return exp2(x * 1.44269504f); }
INL float log(float x) { return log2(x) * .693147181f; }
INL float pow(float x, float y) { return exp2(y * log2(x)); }
INL float atanpoly(float t) {                                   // t in 0 .. 1
    float s = t * t;
    return (((((((-.0047802716f * s + .0245564889f) * s - .0599038538f) * s + .0994270134f) * s - .140294f) * s + .199713719f) * s - .333320933f) * s + .999999911f) * t;
}
INL float atan2(float y, float x) {
    float a = fabs(x), b = fabs(y); bool sw = b > a; float n = sw ? a : b, d = sw ? b : a;
    float r = atanpoly(d == 0 ? 0.f : n * rcp(d));
    r = sw ? 1.57079633f - r : r; r = cast<int>(x) < 0 ? 3.14159265f - r : r;
    return cast<int>(y) < 0 ? -r : r;
}
INL float atan(float x) { return atan2(x, 1.f); }
INL float asin(float x) { return atan2(x, sqrt((1.f - x) * (1.f + x))); }
INL float acos(float x) { return atan2(sqrt((1.f - x) * (1.f + x)), x); }
INL float sinh(float x) { return (exp(x) - exp(-x)) * .5f; }
INL float cosh(float x) { return (exp(x) + exp(-x)) * .5f; }
INL float tanh(float x) { x = clamp(x, -20.f, 20.f); float e = exp(2.f * x); return (e - 1.f) * rcp(e + 1.f); }
INL float asinh(float x) { float r = log(fabs(x) + sqrt(x * x + 1.f)); return x < 0 ? -r : r; }
INL float acosh(float x) { return log(x + sqrt(x * x - 1.f)); }
INL float atanh(float x) { return .5f * log((1.f + x) * rcp(1.f - x)); }
INL float mix(float a, float b, float t) { return a + (b - a) * t; }
INL float step(float e, float x) { return x < e ? 0.f : 1.f; }
INL float smoothstep(float a, float b, float x) { float t = clamp((x - a) * rcp(b - a), 0.f, 1.f); return t * t * (3.f - 2.f * t); }
INL int f2i(float a) { return (int)a; }
INL uint f2u(float a) { return (uint)a; }

INL uint bfi(uint b, uint x, uint o, uint n) { uint m = (n >= 32 ? ~0u : (1u << (n & 31)) - 1) << (o & 31); return n == 0 ? b : (b & ~m) | (x << (o & 31) & m); }
INL uint bfu(uint x, uint o, uint n) { return n == 0 ? 0u : x << ((32 - n - o) & 31) >> ((32 - n) & 31); }
INL uint bfs(uint x, uint o, uint n) { return n == 0 ? 0u : (uint)((int)(x << ((32 - n - o) & 31)) >> ((32 - n) & 31)); }
INL uint bitrev(uint x) { return __builtin_bitreverse32(x); }
INL uint bitcount(uint x) { return __builtin_popcount(x); }
INL uint findlsb(uint x) { return x == 0 ? ~0u : (uint)__builtin_popcount(~x & (x - 1)); }
INL uint findumsb(uint x) { x |= x >> 1; x |= x >> 2; x |= x >> 4; x |= x >> 8; x |= x >> 16; return __builtin_popcount(x) - 1; }
INL uint findsmsb(uint x) { return findumsb(x ^ (uint)((int)x >> 31)); }

// packing
#ifdef TG_138K
INL uint unorm(float x, float s) { x = clamp(x, 0.f, 1.f); return s < 32768.f ? __tg_sat(x, s, .5f) : (uint)(x * s + .5f); }
// 5 or 6 bits before the point of 16, half of one added: where __tg_sat stops is where the number is clamped (a tie may go either way within 1/1024)
// (k138.py: packed; a texel times one number stays packed)
INL uint rgb565(float r, float g, float b) { return __tg_pack(r, g, b); }
#else
INL uint unorm(float x, float s) { return (uint)(clamp(x, 0.f, 1.f) * s + .5f); }
INL uint rgb565(float r, float g, float b) { return unorm(r, 31.f) << 11 | unorm(g, 63.f) << 5 | unorm(b, 31.f); }
#endif
INL uint snorm(float x, float s) { return (uint)ifloors(clamp(x, -1.f, 1.f) * s + .5f); }
template <int N> INL uint packu(const vec<float, N>& a) { const int b = 32 / N; uint r = 0; FOR(i, N) r |= unorm(a.v[i], (float)((1u << b) - 1)) << i * b; return r; }
template <int N> INL uint packs(const vec<float, N>& a) { const int b = 32 / N; uint r = 0; FOR(i, N) r |= (snorm(a.v[i], (float)((1u << (b - 1)) - 1)) & ((1u << b) - 1)) << i * b; return r; }
template <int N> INL vec<float, N> unpacku(uint x) { const int b = 32 / N; vec<float, N> r; FOR(i, N) r.v[i] = (float)(x >> i * b & ((1u << b) - 1)) * (1.f / (float)((1u << b) - 1)); return r; }
template <int N> INL vec<float, N> unpacks(uint x) { const int b = 32 / N; vec<float, N> r; FOR(i, N) r.v[i] = fmax((float)((int)(x << (32 - b - i * b)) >> (32 - b)) * (1.f / (float)((1u << (b - 1)) - 1)), -1.f); return r; }
INL uint f2h(float f) {                                         // toward zero; too large: infinity
    uint x = cast<uint>(f), s = x >> 16 & 0x8000, m = x & 0x7fffffff;
    return s | (m >= 0x7f800001u ? 0x7e00u : m >= 0x47800000u ? 0x7c00u : m < 0x38800000u ? (uint)(cast<float>(m) * 16777216.f) : (m - 0x38000000u) >> 13);
}
INL float h2f(uint h) {
    uint e = h >> 10 & 31, m = h & 1023; float s = (float)m * 5.9604644775390625e-8f;
    uint n = e == 31 ? 0x7f800000u | m << 13 : (e + 112) << 23 | m << 13;
    return cast<float>((e == 0 ? cast<uint>(s) : n) | (h & 0x8000) << 16);
}

// ---- vectors
template <int N> INL float dot(const vec<float, N>& a, const vec<float, N>& b) { float s = a.v[0] * b.v[0]; _Pragma("unroll") for (int i = 1; i < N; i++) s = a.v[i] * b.v[i] + s; return s; }
INL float dot(float a, float b) { return a * b; }
template <class V> INL V fscale(const V& a, float s) { return map<float>([=](float x) __attribute__((always_inline)) { return x * s; }, a); }
template <class V> INL float length(const V& a) { return sqrt(dot(a, a)); }
INL float length(float a) { return fabs(a); }
template <class V> INL V fsubv(const V& a, const V& b) { return map<float>([](float x, float y) __attribute__((always_inline)) { return x - y; }, a, b); }
template <class V> INL V normalize(const V& a) { return fscale(a, invsqrt(dot(a, a))); }
INL float normalize(float a) { return fsign(a); }
INL vec<float, 3> cross(const vec<float, 3>& a, const vec<float, 3>& b) { return {{a.v[1] * b.v[2] - b.v[1] * a.v[2], a.v[2] * b.v[0] - b.v[2] * a.v[0], a.v[0] * b.v[1] - b.v[0] * a.v[1]}}; }
template <class V> INL V reflect(const V& i, const V& n) { float d = 2.f * dot(n, i); return map<float>([=](float x, float y) __attribute__((always_inline)) { return x - d * y; }, i, n); }
template <class V> INL V refract(const V& i, const V& n, float e) {
    float d = dot(n, i), k = 1.f - e * e * (1.f - d * d), t = e * d + sqrt(fmax(k, 0.f));
    return map<float>([=](float x, float y) __attribute__((always_inline)) { return k < 0 ? 0.f : e * x - t * y; }, i, n);
}
template <class V> INL V faceforward(const V& n, const V& i, const V& r) { bool k = dot(r, i) < 0; return map<float>([=](float x) __attribute__((always_inline)) { return k ? x : -x; }, n); }
template <int R, int C> INL vec<float, R> mulmv(const mat<R, C>& m, const vec<float, C>& a) {
    vec<float, R> r;
    FOR(i, R) { float s = m.v[0].v[i] * a.v[0]; _Pragma("unroll") for (int j = 1; j < C; j++) s = m.v[j].v[i] * a.v[j] + s; r.v[i] = s; }
    return r;
}
template <int R, int C> INL vec<float, C> mulvm(const vec<float, R>& a, const mat<R, C>& m) { vec<float, C> r; FOR(j, C) r.v[j] = dot(a, m.v[j]); return r; }
template <int R, int K, int C> INL mat<R, C> mulmm(const mat<R, K>& a, const mat<K, C>& b) { mat<R, C> r; FOR(j, C) r.v[j] = mulmv(a, b.v[j]); return r; }
template <int R, int C> INL mat<R, C> mulms(const mat<R, C>& a, float s) { mat<R, C> r; FOR(j, C) r.v[j] = fscale(a.v[j], s); return r; }
template <int R, int C> INL mat<C, R> transpose(const mat<R, C>& a) { mat<C, R> r; FOR(j, C) FOR(i, R) r.v[i].v[j] = a.v[j].v[i]; return r; }
template <int R, int C> INL mat<R, C> outer(const vec<float, R>& a, const vec<float, C>& b) { mat<R, C> r; FOR(j, C) r.v[j] = fscale(a, b.v[j]); return r; }
INL float det(const mat<2, 2>& m) { return m.v[0].v[0] * m.v[1].v[1] - m.v[1].v[0] * m.v[0].v[1]; }
INL float det(const mat<3, 3>& m) { return dot(m.v[0], cross(m.v[1], m.v[2])); }
template <int N> INL mat<N - 1, N - 1> minor(const mat<N, N>& m, int c, int r) { mat<N - 1, N - 1> o; FOR(j, N - 1) FOR(i, N - 1) o.v[j].v[i] = m.v[j + (j >= c)].v[i + (i >= r)]; return o; }
INL float det(const mat<4, 4>& m) { float s = 0; FOR(j, 4) { float d = m.v[j].v[0] * det(minor(m, j, 0)); s = j & 1 ? s - d : s + d; } return s; }
INL mat<2, 2> inverse(const mat<2, 2>& m) { float k = rcp(det(m)); return {{{{m.v[1].v[1] * k, -m.v[0].v[1] * k}}, {{-m.v[1].v[0] * k, m.v[0].v[0] * k}}}}; }
template <int N> INL mat<N, N> inverse(const mat<N, N>& m) {
    mat<N, N> c; FOR(j, N) FOR(i, N) { float d = det(minor(m, j, i)); c.v[i].v[j] = (i + j) & 1 ? -d : d; }
    float s = 0; FOR(j, N) s = s + m.v[j].v[0] * c.v[0].v[j];
    return mulms(c, rcp(s));
}

// ---- derivatives: differences in the quad
INL float ddxf(float a) { return __tg_quad(a, 1) - __tg_quad(a, 0); }
INL float ddyf(float a) { return __tg_quad(a, 3) - __tg_quad(a, 2); }
INL float fwidthf(float a) { return fabs(ddxf(a)) + fabs(ddyf(a)); }
#ifdef TG_138K                                                  // one difference for all four pixels
INL float ddx(float a) { return __tg_quad(a, 5) - __tg_quad(a, 4); }
INL float ddy(float a) { return __tg_quad(a, 6) - __tg_quad(a, 4); }
#else
INL float ddx(float a) { return ddxf(a); }
INL float ddy(float a) { return ddyf(a); }
#endif
INL float fwidth(float a) { return fabs(ddx(a)) + fabs(ddy(a)); }

// ---- images: one level, 2D. d: the descriptor's place in the constant memory: address, bytes, width | height << 16
struct isize { int w, h; };
#ifndef TG_SIZES
#define TG_SIZES                                                // images whose size the state gives (tocpp.py): no words of their descriptor, a repeat by AND
#endif
INL isize size_of(uint d) { TG_SIZES uint s = __tg_c(d + 8); return {(int)(s & 0xffff), (int)(s >> 16)}; }
enum { REPEAT, CLAMP, MIRROR };
enum { RGBA8, R32F, R32UI, RGB565, D15 };
template <int F> struct texel;
template <> struct texel<RGBA8> { static INL vec<float, 4> of(uint t) { return unpacku<4>(t); } };
template <> struct texel<R32F> { static INL vec<float, 4> of(uint t) { return {{cast<float>(t), 0.f, 0.f, 1.f}}; } };
template <> struct texel<RGB565> { static INL vec<float, 4> of(uint t) { return {{__tg_chan(t, 0), __tg_chan(t, 1), __tg_chan(t, 2), 1.f}}; } };
template <> struct texel<R32UI> { static INL vec<uint, 4> of(uint t) { return {{t, 0u, 0u, 1u}}; } };
template <int W> INL float wrapf(float u) { return W == REPEAT ? u - (float)ifloors(u) : W == MIRROR ? 1.f - fabs(fract(u * .5f) * 2.f - 1.f) : clamp(u, 0.f, 1.f); }
INL int imin(int a, int b) { return a < b ? a : b; }
INL int imax(int a, int b) { return a > b ? a : b; }
template <int W> INL int edge(int i, int n) { return W == REPEAT ? (i < 0 ? i + n : i >= n ? i - n : i) : imin(imax(i, 0), n - 1); }     // i is at most one out
INL uint texelat(uint d, int x, int y) {
#ifdef TG_138K                                                  // rows of 32-bit words
    return __tg_tx((__tg_c(d) >> 1) + (uint)y * ((uint)size_of(d).w * 2) + (uint)x * 2);
#else
    return __tg_texel(x, y, d);
#endif
}
template <int F, int W> INL auto nearest(uint d, const vec<float, 2>& c, int ox, int oy) {
    isize s = size_of(d); int x = ifloors(wrapf<W>(c.v[0]) * (float)s.w) + ox, y = ifloors(wrapf<W>(c.v[1]) * (float)s.h) + oy;
    return texel<F>::of(texelat(d, edge<W>(x, s.w), edge<W>(y, s.h)));
}
struct bil { uint t[4]; float a, b; uint ia, ib; };                          // a, b: how far from the first texel to the second, less .5
#ifdef TG_138K
#define HALF(W) (W == CLAMP ? 0.f : .5f)                         // (clamped: a, b are the whole way)
struct axis { int i, j; float a; uint n; };                             // two neighbours (times m), and where between them
// The nearest whole number instead of the one below: at a tie the second texel's part is 1 or 0, which is the same picture. (A clamped image of one row or column: what follows it is read, its part is 0.)
template <int W> INL axis two(float u, int n, int m, int o) {
    if (W == CLAMP) {                                           // 0 .. 65535 from the first texel's middle to the last one's: where __tg_sat stops is where the place is clamped; times n - 1: the texel, and 16 bits between it and the next
        float k = 65536.f * rcp((float)(n - 1)); uint p = (__tg_sat(u, k * (float)n, k * ((float)o - .5f) - 32768.f) ^ 0x8000) * (uint)(n - 1); int i = (int)(p >> 16) * m; return {i, i + m, (float)(p & 0xffff) * (1.f / 65536.f), p >> 8 & 255};
    }
    float x = (u - __tg_nearf(u)) * (float)n;
    if (__builtin_constant_p(n) && (n & (n - 1)) == 0 && n <= 256) {      // the texel and, in 1/256, the way to the next one are bits of one number
        uint p = __tg_fix(u - __tg_nearf(u), (float)(n * 256), -128.f); int i = (int)(p >> 8) & (n - 1); return {i * m, ((i + 1) & (n - 1)) * m, (float)(p & 255) * (1.f / 256.f) - .5f, p & 255};
    }
    int j = __tg_wrap(__tg_near(x, m - 1), n * m); float a = x - __tg_nearf(x); return {j == 0 ? n * m - m : j - m, j, a, (uint)__tg_short(a * 256.f + 128.5f)};
}
#else
#define HALF(W) .5f
#endif
template <int W> INL bil four(uint d, const vec<float, 2>& c, int ox, int oy) {
    isize s = size_of(d);
#ifdef TG_138K
    if (W == CLAMP || W == REPEAT && __builtin_constant_p(ox) && __builtin_constant_p(oy) && ox == 0 && oy == 0) {
        axis x = two<W>(c.v[0], s.w, 2, ox), y = two<W>(c.v[1], s.h, 1, oy); uint r = (uint)s.w * 2, p = (__tg_c(d) >> 1) + (uint)y.i * r, q = W == CLAMP ? p + r : (__tg_c(d) >> 1) + (uint)y.j * r;
        if (W == CLAMP) { p += (uint)x.i; q = p + r; return {{__tg_tx(p), __tg_tx(p + 2), __tg_tx(q), __tg_tx(q + 2)}, x.a, y.a, x.n, y.n}; }
        return {{__tg_tx(p + (uint)x.i), __tg_tx(p + (uint)x.j), __tg_tx(q + (uint)x.i), __tg_tx(q + (uint)x.j)}, x.a, y.a, x.n, y.n};
    }
#endif
    float u = wrapf<W>(c.v[0]) * (float)s.w - .5f, v = wrapf<W>(c.v[1]) * (float)s.h - .5f; int x = ifloors(u), y = ifloors(v);
    int x0 = edge<W>(x + ox, s.w), x1 = edge<W>(x + 1 + ox, s.w), y0 = edge<W>(y + oy, s.h), y1 = edge<W>(y + 1 + oy, s.h);
    float a = u - (float)x - .5f, b = v - (float)y - .5f;
    return {{texelat(d, x0, y0), texelat(d, x1, y0), texelat(d, x0, y1), texelat(d, x1, y1)}, a, b
#ifdef TG_138K
        , (uint)__tg_short(a * 256.f + 128.5f), (uint)__tg_short(b * 256.f + 128.5f)
#endif
        };
}
template <int F, int W> INL vec<float, 4> linear(uint d, const vec<float, 2>& c, int ox, int oy) {
    bil q = four<W>(d, c, ox, oy); vec<float, 4> r;
#ifdef TG_138K
    if (F == RGBA8) {                                           // two channels at a time in 32 bits; the parts of the four texels: 8 bits, together 256
        uint a = q.ia, b = q.ib, w3 = a * b >> 8, w2 = b - w3, w[4] = {256 - a - w2, a - w3, w2, w3}, e = 0, o = 0;
        FOR(k, 4) { e += q.t[k] * w[k]; o += (q.t[k] >> 8 & 0xff00ff) * w[k]; }
        e -= o << 8;                                            // (what is left of the whole sum: the other two)
        const float s = 1.f / 65280.f; return {{(float)(e & 0xffff) * s, (float)(o & 0xffff) * s, (float)(e >> 16) * s, (float)(o >> 16) * s}};
    }
#endif
    if (HALF(W) != 0.f) { q.a += .5f; q.b += .5f; }
    if (F == RGBA8) {                                           // the factor 1 / 255 comes last
        FOR(i, 4) { float t[4]; FOR(k, 4) t[k] = (float)(q.t[k] >> 8 * i & 255); r.v[i] = mix(mix(t[0], t[1], q.a), mix(t[2], t[3], q.a), q.b) * (1.f / 255.f); }
        return r;
    }
    vec<float, 4> t[4]; FOR(k, 4) t[k] = texel<F>::of(q.t[k]);
    FOR(i, 4) r.v[i] = mix(mix(t[0].v[i], t[1].v[i], q.a), mix(t[2].v[i], t[3].v[i], q.a), q.b);
    return r;
}
// the image that is the raster unit's texture (138K, 5-6-5, w x h: powers of 2 up to 256, repeated)
#ifdef TG_TEXLF                                                 // (a circuit from 2026-12-30 on)
INL vec<float, 4> unitlinear(const vec<float, 2>& c, float w, float h) { return texel<RGB565>::of(__tg_texlf(c.v[0], c.v[1])); }
#else
INL vec<float, 4> unitlinear(const vec<float, 2>& c, float w, float h) { return texel<RGB565>::of(__tg_texl(__tg_place(c.v[0], w), __tg_place(c.v[1], h))); }
#endif
// depth comparison (sampler2DShadow): 1 where ref <= the texel; linear: the part of the four texels where it holds
template <int F, int W, int L> INL float shadow(uint d, const vec<float, 2>& c, float ref, int ox, int oy) {
    if (!L) return ref <= nearest<F, W>(d, c, ox, oy).v[0] ? 1.f : 0.f;
    bil q = four<W>(d, c, ox, oy); if (HALF(W) != 0.f) { q.a += .5f; q.b += .5f; } float t[4]; FOR(k, 4) t[k] = ref <= texel<F>::of(q.t[k]).v[0] ? 1.f : 0.f;
    return mix(mix(t[0], t[1], q.a), mix(t[2], t[3], q.a), q.b);
}
// an image that is a part of the raster unit's texture (138K): X, Y: its place in units of 1 / 256 texel, W, H: its size; the nearest texel, and the coordinate stays inside
template <int F, int X, int Y, int W, int H> INL uint unit(const vec<float, 2>& c) { return __tg_tex(__tg_sat(c.v[0], (float)W, (float)X), __tg_sat(c.v[1], (float)H, (float)Y)); }
template <int F, int X, int Y, int W, int H> INL float unitshadow(const vec<float, 2>& c, float ref) { return __tg_before(unit<F, X, Y, W, H>(c), __tg_sat(ref, 32767.f, 0.f)) ? 0.f : 1.f; }      // (D15: depth * 32767; ref in 0 .. 1)
template <int F> INL auto fetch(uint d, int x, int y) { return texel<F>::of(texelat(d, x, y)); }
