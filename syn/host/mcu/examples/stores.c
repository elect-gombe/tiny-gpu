// sb, sh and sw in random order against a copy kept with sw alone (issue 19): 8 KB of data, twice the data cache. RVP=1 syn/host/mcu/mk.sh syn/host/mcu/examples/stores.c out/stores.hex -Isyn/host/mcu
// out, a line a round: the round, sb + sh done, wrong words, first wrong word, its value, the value it should have
#include "gpu.h"
#define UN 180
#define SDELAY 179
#include "uart.h"
#define A 0x7C0000u
#define B 0x7C8000u
#define N 2048u
#define W ((volatile u32 *)A)
#define S ((volatile u32 *)B)
int main(void) {
    u32 x = 0x1234567;
    for (u32 i = 0; i < N; i++) W[i] = S[i] = i * 0x9E3779B9u;
    for (u32 r = 0;; r++) {
        u32 part = 0, bad = 0, at = 0, g = 0, w = 0;
        for (u32 k = 0; k < 100000; k++) {
            x ^= x << 13; x ^= x >> 17; x ^= x << 5;
            u32 a = (k & 64 ? x & 0x1FFF : x & 0xFF), v = x * 0x9E3779B9u, i = a >> 2, s = 8 * (a & 3);      // far apart, then close together
            switch (x >> 28 & 3) {
            case 0: W[i] = v; S[i] = v; break;
            case 1: s &= 16; *(volatile unsigned short *)(A + (a & ~1u)) = v; S[i] = (S[i] & ~(0xFFFFu << s)) | (v & 0xFFFF) << s; part++; break;
            default: *(volatile unsigned char *)(A + a) = v; S[i] = (S[i] & ~(255u << s)) | (v & 255) << s; part++;
            }
        }
        for (u32 i = 0; i < N; i++) { u32 p = W[i], q = S[i]; if (p != q) { if (!bad++) at = i, g = p, w = q; W[i] = q; } }
        hex(r); hex(part); hex(bad); hex(at); hex(g); hex(w); nl();
    }
}
