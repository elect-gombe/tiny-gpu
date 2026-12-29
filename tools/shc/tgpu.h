// The shader language of tools/shc for the core with 32-bit integers (I32 = 1): C++ for clang --target=armv7, without a library.
//
//   PIXEL(name)(float x, float y)  or  (float x, float y, int px, int py): one call a pixel; x, y from the triangle's first vertex, px, py on the screen.
//       tri(k): the triangle's number k; tex(u, v): a texel (8.8 coordinates); emit(colour, depth) comes last.
//   frame(k), k = 0 .. 15: C[16 + k], a number of the launch, the same for all threads; x * frame(k) + y and x * tri(k) + y are one instruction. framei(k), trii(k): as integers.
//   KERNEL(name)(): one call a thread; index() = block_id() * 4 + thread_id(). Every thread may take its own way (if, loops).
//   mem<R, T> p(address): data region R (0 .. 3), T = int or float, 32 bits each; p[i] reads and writes the i-th. Addresses count 16-bit halves and are even.
//       R = 0: an address with bit 22 (sdram(word)) is a place in the whole SDRAM; R = 2: the shared memory. ring<T>: the vertex memory (region 0 from 0x8000 on).
//       The compiler takes mem<2>, ring and the rest for three memories that have nothing in common: accesses of different ones may change places.
#pragma once
typedef unsigned int uint;
typedef unsigned int uint32;
extern "C" {
[[gnu::pure, gnu::nothrow]] int __tg_ld(int s, int a);              // s: 0 anything else, 1 the shared memory, 2 the vertex memory
[[gnu::pure, gnu::nothrow]] float __tg_ldf(int s, int a);
[[gnu::nothrow]] void __tg_st(int s, int a, int v);
[[gnu::nothrow]] void __tg_stf(int s, int a, float v);
[[gnu::nothrow]] void __tg_done(int s, int a, int v);
[[gnu::const, gnu::nothrow]] float __tg_cf(int k);
[[gnu::const, gnu::nothrow]] int __tg_c(int k);
[[gnu::const, gnu::nothrow]] uint __tg_tex(int u, int v);
[[gnu::const, gnu::nothrow]] uint __tg_fcvti(float a);              // the lower 16 bits, 0 above
[[gnu::const, gnu::nothrow]] float __tg_fcvts(int a);               // of the lower 16 bits
[[gnu::const, gnu::nothrow]] int __tg_shade(int c, int l);
[[gnu::const, gnu::nothrow]] int __tg_block();
[[gnu::const, gnu::nothrow]] int __tg_thread();
[[gnu::nothrow]] int __tg_all(int a);
[[gnu::const, gnu::nothrow]] int __tg_keep(int a);
[[gnu::nothrow]] void __tg_emit(int c, int z, int raw);
}
#define PIXEL(n) extern "C" void px_##n
#define KERNEL(n) extern "C" void kn_##n
#define INL inline __attribute__((always_inline))
#define UNROLL _Pragma("unroll")
#define NO_UNROLL _Pragma("clang loop unroll(disable)")
// First in a function or a { }: sums and products of floats there may be taken in another order and a / c become a * (1 / c): results differ in their last bits. EXACT: not here, whatever --fast says
#define FAST _Pragma("clang fp reassociate(on) reciprocal(on)")
#define EXACT _Pragma("clang fp reassociate(off) reciprocal(off)")
#define IN_LINE __attribute__((always_inline))      // a lambda's

INL float tri(int k) { return __tg_cf(k); }
INL float frame(int k) { return __tg_cf(16 + k); }
INL int trii(int k) { return __tg_c(k); }
INL int framei(int k) { return __tg_c(16 + k); }
INL int tex(int u, int v) { return __tg_tex(u, v); }
INL float rcp(float a) { return 1.0f / a; }
INL float to_float(int a) { return __tg_fcvts(a); }            // of the lower 16 bits, with their sign: one instruction. (float)a: of all 32, one where the compiler sees that 16 hold it, else four
INL int to_int(float a) { return (short)__tg_fcvti(a); }       // toward zero, stops at -32768 and 32767
INL int hi(float a) { return __builtin_bit_cast(uint, a) >> 16; }
INL float bits(uint32 b) { return __builtin_bit_cast(float, b); }
INL uint32 bits_of(float a) { return __builtin_bit_cast(uint32, a); }
INL uint mulhu(uint a, uint b) { return (unsigned long long)a * b >> 32; }
INL int min(int a, int b) { return a < b ? a : b; }
INL int max(int a, int b) { return a > b ? a : b; }
INL float fmin(float a, float b) { return a < b ? a : b; }
INL float fmax(float a, float b) { return a < b ? b : a; }
INL int shade(int c, int light) { return __tg_shade(c, light); }      // bit 15 of light is set: the RGB565 colour c less 1/4 of red, 1/4 + 1/8 of green and of blue; else c
INL int below(int a, int b) { return a < b; }
INL int block_id() { return __tg_block(); }
INL int thread_id() { return __tg_thread(); }
#ifndef TG_LANES
#define TG_LANES 4                                             // threads of a warp (138K: -D TG_LANES=32)
#endif
INL int index() { return __tg_block() * TG_LANES + __tg_thread(); }
INL int lo16(int w) { return (short)w; }                       // a word's halves, signed
INL int hi16(int w) { return w >> 16; }
INL int pack(int lo, int hi) { return (lo & 0xFFFF) | hi << 16; }
INL int keep(int a) { return __tg_keep(a); }                   // a, but clang does not see what it is: it makes no copies of the code for a number it knows on one of the ways to it, and changes no condition into a branch
INL bool all_differ(int a, int b) { return a != b; }
// all four threads have bit 15 of a set (a < 0), for a branch of the whole warp: what it may skip because none of its threads needs it. Not where threads have gone different ways
INL bool all_negative(int a) { return __tg_all(a) != 0; }
INL void emit(int c, int z) { __tg_emit(c, z, 0); }            // z: signed depth
INL void emit_raw(int c, int z) { __tg_emit(c, z, 1); }        // z: unsigned depth
constexpr int sdram(uint word) { return 0x400000 | word * 2; }

template <int S, class T> struct ref;
template <int S> struct ref<S, int> {
    int a;
    INL operator int() const { return __tg_ld(S, a); }
    INL int operator=(int v) const { __tg_st(S, a, v); return v; }
    INL int operator=(const ref& b) const { return *this = (int)b; }
};
template <int S> struct ref<S, float> {
    int a;
    INL operator float() const { return __tg_ldf(S, a); }
    INL float operator=(float v) const { __tg_stf(S, a, v); return v; }
    INL float operator=(const ref& b) const { return *this = (float)b; }
};
template <int S, int BASE, class T> struct memory {
    int a;
    INL explicit memory(int x) : a(x + BASE) {}
    INL ref<S, T> operator[](int i) const { return {a + i * 2}; }
    INL memory operator+(int i) const { return memory(a - BASE + i * 2); }
    template <class U> INL memory<S, BASE, U> as() const { return memory<S, BASE, U>(a - BASE); }
    INL void done(int i, int v) const { __tg_done(S, a + i * 2, v); }      // a store that comes after all other accesses of this memory (the shared memory's sign that a slot is finished or free)
};
template <int R, class T> using mem = memory<R == 2 ? 1 : 0, R * 0x10000, T>;
template <class T> using ring = memory<2, 0, T>;
struct vec3 { float x, y, z; };
INL vec3 operator+(vec3 a, vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
INL vec3 operator-(vec3 a, vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
INL vec3 operator*(vec3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
INL float dot(vec3 a, vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
