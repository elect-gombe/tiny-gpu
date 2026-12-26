/* flashdump.sv: whenever the host sends something, "DMP\n", FROM .. FROM + BYTES of the flash as they are, two sums of the words (first byte highest) */
#include "gpu.h"
#include "uart.h"
#ifndef FROM
#define FROM 0x100000
#define BYTES 0x80000
#endif
static __attribute__((noinline)) void word(u32 w) { for (int k = 4; k; k--, w <<= 8) put(w >> 24); }
int main(void) {
    for (;;) {
        while (status() & 128);
        u32 a = 0, b = 0; P4("DMP\n"); flash_open(FROM);
        for (u32 n = BYTES / 4; n; n--) { u32 w = flash_next(); a += w; b += a; word(w); }
        flash_cs(1); word(a); word(b);
    }
}
