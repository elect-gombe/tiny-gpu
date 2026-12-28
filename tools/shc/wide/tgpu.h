// The shader language of tools/shc: C++ for clang --target=msp430 (int and pointers have 16 bits, float 32), without a library.
//
//   PIXEL(name)(float x, float y)  or  (float x, float y, int px, int py): one call a pixel; x, y from the triangle's first vertex, px, py on the screen.
//       tri(k): the triangle's constant k; tex(u, v): a texel (8.8 coordinates); emit(colour, depth) comes last. A branch may depend on tri(k), not on the pixel.
//   frame(k), k = 0 .. 15: a number the host writes before the frame (register 12), the same for all; x * frame(k) + y and x * tri(k) + y are one instruction.
//   KERNEL(name)(): one call a thread; block_id(), thread_id(). Loops run the same number of times in the 4 threads of a block.
//   mem<R, T> p(address): data region R (0 .. 3), T = int or float; p[i] reads and writes; addresses count 16-bit words, a float has an even one.
//       Region 2 is the shared memory: addresses count modulo 8192, and a loop walks through at most 8191 slots of 32 words.
#pragma once
typedef unsigned int uint;
typedef unsigned long uint32;
extern "C" {
[[gnu::pure, gnu::nothrow]] int __tg_ld(int r, int a);
[[gnu::pure, gnu::nothrow]] float __tg_ldf(int r, int a);
[[gnu::nothrow]] void __tg_st(int r, int a, int v);
[[gnu::nothrow]] void __tg_stf(int r, int a, float v);
[[gnu::const, gnu::nothrow]] float __tg_tri(int k);
[[gnu::const, gnu::nothrow]] float __tg_frame(int k);
[[gnu::const, gnu::nothrow]] int __tg_tex(int u, int v);
[[gnu::const, gnu::nothrow]] float __tg_rcp(float a);
[[gnu::const, gnu::nothrow]] int __tg_hi(float a);
[[gnu::const, gnu::nothrow]] uint __tg_mulhu(uint a, uint b);
[[gnu::const, gnu::nothrow]] int __tg_min(int a, int b);
[[gnu::const, gnu::nothrow]] int __tg_max(int a, int b);
[[gnu::const, gnu::nothrow]] int __tg_shade(int c, int l);
[[gnu::const, gnu::nothrow]] int __tg_block();
[[gnu::const, gnu::nothrow]] int __tg_thread();
[[gnu::const, gnu::nothrow]] int __tg_same(int a);
[[gnu::const, gnu::nothrow]] int __tg_all(int a);
[[gnu::nothrow]] void __tg_emit(int c, int z, int raw);
}
#define PIXEL(n) extern "C" void px_##n
#define KERNEL(n) extern "C" void kn_##n
#define INL inline __attribute__((always_inline))
#define UNROLL _Pragma("unroll")                      // before a loop: all its turns one after another (clang does it by itself for short ones)
#define NO_UNROLL _Pragma("clang loop unroll(disable)")
#define IN_LINE __attribute__((always_inline))      // a lambda's

INL float tri(int k) { return __tg_tri(k); }
INL float frame(int k) { return __tg_frame(k); }
INL int tex(int u, int v) { return __tg_tex(u, v); }
INL float rcp(float a) { return __tg_rcp(a); }
INL float to_float(int a) { return (float)a; }
INL int to_int(float a) { return (int)a; }                     // toward zero
INL int hi(float a) { return __tg_hi(a); }                     // the upper 16 bits of the number: bit 15 is the sign
INL float bits(uint32 b) { return __builtin_bit_cast(float, b); }
INL uint mulhu(uint a, uint b) { return __tg_mulhu(a, b); }
INL int min(int a, int b) { return __tg_min(a, b); }           // signed
INL int max(int a, int b) { return __tg_max(a, b); }
INL int shade(int c, int light) { return __tg_shade(c, light); }      // light < 0: the RGB565 colour c less 1/4 of red, 1/4 + 1/8 of green and of blue; else c (one instruction, SHADE)
INL int below(int a, int b) { return (uint)(a - b) >> 15; }    // 1 if a < b (a - b within 16 bits), else 0: 2 instructions
INL int block_id() { return __tg_block(); }
INL int thread_id() { return __tg_thread(); }
// a != b, for a branch: a and b may differ between the threads, but the answer is the same for the 4 threads of a block (the program sees to it; thread 0's counts)
INL bool all_differ(int a, int b) { return __tg_same(a) != __tg_same(b); }
// all four threads have a < 0, for a branch (one comparison: BRp): what a warp may skip because none of its threads needs it
INL bool all_negative(int a) { return __tg_all(a) != 0; }
INL void emit(int c, int z) { __tg_emit(c, z, 0); }            // z: signed depth
INL void emit_raw(int c, int z) { __tg_emit(c, z, 1); }        // z: unsigned depth

template <int R, class T> struct ref;
template <int R> struct ref<R, int> {
    int a;
    INL operator int() const { return __tg_ld(R, a); }
    INL int operator=(int v) const { __tg_st(R, a, v); return v; }
    INL int operator=(const ref& b) const { return *this = (int)b; }
};
template <int R> struct ref<R, float> {
    int a;
    INL operator float() const { return __tg_ldf(R, a); }
    INL float operator=(float v) const { __tg_stf(R, a, v); return v; }
    INL float operator=(const ref& b) const { return *this = (float)b; }
};
template <int R, class T> struct mem {
    int a;
    INL explicit mem(int x) : a(x) {}
    INL ref<R, T> operator[](int i) const { return {a + i * (int)(sizeof(T) / 2)}; }
    INL mem operator+(int i) const { return mem(a + i * (int)(sizeof(T) / 2)); }
    template <class U> INL mem<R, U> as() const { return mem<R, U>(a); }
};
struct vec3 { float x, y, z; };
INL vec3 operator+(vec3 a, vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
INL vec3 operator-(vec3 a, vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
INL vec3 operator*(vec3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
INL float dot(vec3 a, vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
