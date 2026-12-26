/* The SDRAM through the host buffer, over the serial line: a few bursts as written and as read, then counts over 64K words: words that differ, bits that were 0 / 1 and should not, by place in the burst; read twice (does it read the same again) */
#include "gpu.h"
#include "uart.h"
static u32 pat(u32 a, u32 k) { u32 v = a * 5 + (a << 16) + (a << 27 | a >> 5); return k == 0 ? v : k == 1 ? ~v : k == 2 ? 0 : k == 3 ? 0xFFFFFFFF : (a & 1) ? 0xAAAAAAAA : 0x55555555; }
static __attribute__((noinline)) void wr(u32 at, u32 k) { IO[128] = at; for (int i = 0; i < 8; i++) IO[64 + i] = pat(at + i, k); }
int main(void) {
    for (u32 k = 0; k < 5; k++) {
        P4("pat "); hex(k); nl();
        for (u32 a = 0; a < 65536; a += 8) wr(a, k);
        for (u32 a = 0; a < 24; a += 8) { IO[131] = a; for (int i = 0; i < 8; i++) { u32 v = IO[136 + i]; hex(pat(a + i, k)); hex(v); if (i & 1) nl(); } }
        u32 bad = 0, lo = 0, hi = 0, diff = 0, pos = 0;
        for (u32 a = 0; a < 65536; a += 8) {
            u32 s = 0, t = 0; IO[131] = a;
            for (int i = 0; i < 8; i++) { u32 v = IO[136 + i], w = pat(a + i, k); s += v; if (v != w) { bad++; lo |= w & ~v; hi |= v & ~w; pos |= 1 << i; } }
            IO[131] = a; for (int i = 0; i < 8; i++) t += IO[136 + i];
            diff += s != t;
        }
        P4("bad "); hex(bad); hex(lo); hex(hi); hex(pos); hex(diff); nl();
    }
    P4("end "); nl();
    return 0;
}
