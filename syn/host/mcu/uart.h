/* A serial line bit by bit: 27 + 11 * UN cycles a bit. UN = 47: 115200 baud at 63 MHz (0.5% fast); 1 in the simulation. No strings (the memory has words only): four characters at a time */
#if defined RVP && !defined UN       /* rv_pipe.sv: 6 + 3 * UN cycles a bit */
#define UN 180
#endif
#ifndef UN
#define UN 47
#endif
#ifdef AE350                        /* the chip's CPU: the bit times from its cycle counter */
#ifndef CPU_HZ
#define CPU_HZ 800000000u
#endif
static __attribute__((noinline)) void put(u32 c) {
    u32 v = (c & 255) << 1 | 0x200, t; __asm__ volatile("csrr %0, mcycle" : "=r"(t));
    for (int n = 10; n; n--, v >>= 1) { IO[132] = v & 1; t += CPU_HZ / 115200u; u32 now; do __asm__ volatile("csrr %0, mcycle" : "=r"(now)); while ((int)(now - t) < 0); }
}
#else
static __attribute__((noinline)) void put(u32 c) {
    u32 v = (c & 255) << 1 | 0x200, n = 10, t; volatile u32 *p = &IO[132];
    __asm__ volatile("1: sw %0, 0(%3)\n srli %0, %0, 1\n li %2, %4\n2: addi %2, %2, -1\n bnez %2, 2b\n addi %1, %1, -1\n bnez %1, 1b" : "+r"(v), "+r"(n), "=&r"(t) : "r"(p), "i"(UN));
}
#endif
static __attribute__((noinline)) void put4(u32 w) { for (; w; w >>= 8) put(w); }
#define W4(s) ((u32)s[0] | (u32)s[1] << 8 | (u32)s[2] << 16 | (u32)s[3] << 24)
#define P4(s) put4(W4(s))
static __attribute__((noinline)) void hex(u32 v) { put(' '); for (int i = 8; i; i--, v <<= 4) { u32 d = v >> 28; put(d > 9 ? d + 87 : d + 48); } }
static void nl(void) { put4(13 | 10 << 8); }
