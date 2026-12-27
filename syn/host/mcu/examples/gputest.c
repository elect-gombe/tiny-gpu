// Random operands through the GPU's instructions (gputest.s), checked by the CPU, round after round with another number of threads each.
// A circuit from before issue 20's fix runs up to a multiple of 4 threads: rounds with another number report wrong words there.
//   python3 syn/host/mcu/gpuasm.py syn/host/mcu/examples/gputest.s gputest_gpu OUT/gputest_gpu.h; RVP=1 syn/host/mcu/mk.sh syn/host/mcu/examples/gputest.c OUT/gputest.hex -Isyn/host/mcu -IOUT
#include "../gpu.h"
#define UN 180
#define SDELAY 179
#include "../uart.h"
#include "gputest_gpu.h"
#define PROG 0x100000u
#define LIST 0x101000u
#define IN 0x102000u
#define OUT 0x108000u
#define ANY 0x110000u
#define MEM(w) ((volatile u32 *)((w) * 4))
static void flush(u32 word, u32 n) { for (u32 i = 0; i < n + 8; i += 8) MEM(0x10000000u | (word + i))[0] = 0; }
static u32 x = 0x2463534;
static u32 rnd(void) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; }
static u32 val(void) {
    u32 k = rnd(), v = rnd();
    switch (k & 7) {
    case 0: return v & 7;
    case 1: return ~(v & 7);
    case 2: return 0x80000000u + (v & 3) - 2;
    case 3: return v >> (k >> 8 & 31);
    default: return v;
    }
}
static u32 hi(u32 a, u32 b) { u32 r; __asm__("mulhu %0, %1, %2" : "=r"(r) : "r"(a), "r"(b)); return r; }
static int s16(u32 v) { return (short)v; }
int main(void) {
    u32 code[8];
    for (u32 k = 0; k < sizeof gputest_gpu / 4; k += 8) {
        for (u32 i = 0; i < 8; i++) code[i] = k + i < sizeof gputest_gpu / 4 ? gputest_gpu[k + i] : 0;
        burst(PROG + k, code);
    }
    for (u32 r = 0;; r++) {
        u32 n = 1 + (rnd() & 1023); if (r & 1) n = (n + 3) & ~3u; if (n > 1020) n = 1020;
        u32 key = rnd(), bad = 0, ft = 0, fw = 0, fg = 0, fx = 0, all = (n + 3) & ~3u;
        for (u32 i = 0; i < all; i++) { MEM(IN)[2 * i] = val(); MEM(IN)[2 * i + 1] = (rnd() & 7) ? val() : MEM(IN)[2 * i]; }
        for (u32 i = 0; i < 24 * (all + 4); i++) MEM(OUT)[i] = 0xA5A5A5A5u;
        for (u32 i = 0; i < all + 4; i++) MEM(ANY)[i] = 0xA5A5A5A5u;
        flush(IN, 2 * all); flush(OUT, 24 * (all + 4)); flush(ANY, all + 4);
        static u32 c[8]; static const u32 z[8] = {0}; c[0] = key; c[1] = 0x400000u + 2 * ANY;
        u32 w[8] = {3, n, IN, OUT, IN, IN, PROG, 0};
        burst(LIST, w); burst(LIST + 8, c); burst(LIST + 16, z); run_list(LIST);
        for (u32 i = 0; i < all + 4; i++) {
            u32 a = i < all ? MEM(IN)[2 * i] : 0, b = i < all ? MEM(IN)[2 * i + 1] : 0, p = a & 127, q = b & 127, m = 0;
            u32 e[24] = {a + b, a - b, a & b, a | b, a ^ b, a << (b & 31), a >> (b & 31), a * b, hi(a, b), a == b, (int)a < (int)b, a < b,
                         (b & 1) ? 77 : a, (a & 1) ? a + 1 : b + 2, 0, key + i, p + q, p - q, p * q, 0, p < q, 0, (u32)(s16(a) < s16(b) ? s16(a) : s16(b)), (u32)(s16(a) > s16(b) ? s16(a) : s16(b))};
            for (u32 k = 0; k < (a & 7); k++) m += b;
            e[14] = m;
            for (u32 k = 0; k < 25; k++) {
                u32 g = k < 24 ? MEM(OUT)[24 * i + k] : MEM(ANY)[i], want = k < 24 ? e[k] : a, ok;
                if (i >= n) want = 0xA5A5A5A5u, ok = g == want;
                else if (k >= 16 && k <= 18) want &= 0xFFFF, ok = g == want;                          // FCVTI: int16, zeros above
                else if (k == 19) { u32 t = p * q, s = 0; if (t) { while (!(t >> 31 - s)) s++; want = (127 + 31 - s) << 23 | (t << (s + 1)) >> 9; } else want = 0; ok = g == want; }
                else if (k == 21) ok = g - 0x3F7FF000u <= 0x1800u, want = 0x3F800000u;
                else if (k >= 22 && k < 24) want = (a & b & 0xFFFF0000u) | (want & 0xFFFF), ok = g == want;      // MIN16, MAX16: the low halves' result; above it a & b
                else ok = g == want;
                if (!ok && !bad++) ft = i, fw = k, fg = g, fx = want;
            }
        }
        hex(r); hex(n); hex(bad); hex(ft); hex(fw); hex(fg); hex(fx); nl();
    }
}
