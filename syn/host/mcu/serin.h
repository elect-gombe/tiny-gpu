/* Bytes from the serial line: waits for a start bit, returns in the middle of the stop bit. SDELAY: a bit, as D of bootser.S (46: 115200 baud at 63 MHz) */
#if defined RVP && !defined SDELAY   /* rv_pipe.sv: 10 + 3 * SDELAY cycles a bit */
#define SDELAY 179
#endif
#ifndef SDELAY
#define SDELAY 46
#endif
static __attribute__((noinline)) u32 byte(void) {
    u32 b, n = 10, t; while ((b = status() & 128) != 0);
    __asm__ volatile(" li %2, %4\n j 2f\n1: lw %2, 0(%3)\n andi %2, %2, 128\n srli %0, %0, 1\n or %0, %0, %2\n li %2, %5\n2: addi %2, %2, -1\n bnez %2, 2b\n addi %1, %1, -1\n bnez %1, 1b"
        : "+r"(b), "+r"(n), "=&r"(t) : "r"(IO), "i"((SDELAY - 1) / 2), "i"(SDELAY));
    return b;
}
/* after bytes FF any low bit is a start bit; a 00 ends the pause */
static void sync(void) { while (byte()); }
