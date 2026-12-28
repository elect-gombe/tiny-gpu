/* Everything of the reel (reel.py), once, over the serial line or, with FLASH, from the flash that boot.S left reading behind this program: pieces of {bursts of 8 words, address, words}, 0, the sum; then reel.cpp, which came along, starts */
#include "../gpu.h"
#define UN 180
#define SDELAY 179
#include "../uart.h"
#ifdef FLASH
static u32 word(void) { return flash_next(); }
#else
static __attribute__((noinline)) u32 recv(void) {       /* a byte (model.cpp) */
    u32 w = 0, t, n, d; volatile u32 *p = &IO[0];
    __asm__ volatile("1: lw %1, 0(%4)\n andi %1, %1, 128\n bnez %1, 1b\n li %2, 10\n li %3, 90\n j 3f\n2: lw %3, 0(%4)\n andi %3, %3, 128\n srli %1, %1, 1\n or %1, %1, %3\n li %3, 179\n"
                     "3: addi %3, %3, -1\n bnez %3, 3b\n addi %2, %2, -1\n bnez %2, 2b" : "=r"(w), "=&r"(t), "=&r"(n), "=&r"(d) : "r"(p));
    return t;
}
static u32 word(void) { u32 v = 0; for (int b = 0; b < 4; b++) v = v << 8 | recv(); return v; }
#endif
#ifdef FLASH
#include "serial_words.h"               /* SERIAL[32]: bootser.S, which waits for a program of 16384 bytes on the serial line (reel.py) */
/* The circuit's own loader only reads the flash, so that one circuit does for both: a PC that wants to send something else sends zeros in the first second and a half
   (reel.py take). Then bootser.S goes where it is in a circuit that has it, and takes over after a "pc" */
static void pc_first(void) {
    u32 f = status(), was = 128, edges = 0, fields = 0;
    for (u32 n = 0; fields < 90 && n < 20000000; n++) {
        u32 v = status(), b = v & 128;
        if ((int)(v ^ f) < 0) { f = v; fields++; }
        if (was && !b && ++edges == 8) {
            flash_cs(1); P4("pc"); nl(); volatile u32 *to = (volatile u32 *)0x7FFF80; for (int i = 0; i < 32; i++) to[i] = SERIAL[i];
            __asm__ volatile("jr %0" : : "r"(to)); __builtin_unreachable();
        }
        was = b;
    }
}
#endif
int main(void) {
    u32 n, a = 0, b = 0, bad = 0;
#ifdef FLASH
    pc_first();
#endif
    P4("load"); nl();
#ifndef FLASH
    for (u32 m = 0; m != 0x253;) m = (m << 8 | recv()) & 0xFFFF;
#endif
    while ((n = word()) != 0) for (u32 at = word(); n; n--, at += 8) {
        u32 w[8]; for (int i = 0; i < 8; i++) { w[i] = word(); a += w[i]; b += a; }
        burst(at, w); IO[131] = at; for (int i = 0; i < 8; i++) bad += IO[136 + i] != w[i];
    }
    bad |= word() ^ b;
    P4("sum "); hex(bad); nl();
#ifdef FLASH
    flash_cs(1);
#endif
    while (bad) ;
    __asm__ volatile("jr %0" : : "r"(0x7F8000)); __builtin_unreachable();
}
