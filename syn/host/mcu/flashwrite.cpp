/* Writes sectors (4096 bytes) of the board's flash, sent over the serial line (flashwrite.py): only what is different from what was written last. Never below byte 0x100000, where the circuit is.
   "Write enable" needs a transfer of 8 bits (spi_host.sv, 138): on a circuit without it the program says "wel 0" and writes nothing.
   In: some bytes FF (the cache gets the program; the pause while a page is being written), 5A, {address, 64 words, their check sum inverted}: a page of 256 bytes; address + 1: erase its sector
   ("er"); 1: which pages of the sector are written ("got", a bit each, how often the flash was asked while erasing and writing); 2: the end. What does not come right is not answered. A page fits
   in the cache: with a whole sector at once the cache wrote back to the SDRAM in the middle and bytes got lost. A plain sum is not enough: the highest bit went wrong in a word and in the sum.
   Out, first: "wel 1", the flash's name, its state, how often it can be asked in 16 fields of the screen (267 ms) */
#include "gpu.h"
#ifndef RATE
#define RATE 1000000            /* both ways */
#endif
#define CYC (63000000 / RATE)
#define UN ((CYC - 6) / 3)
#include "uart.h"
#define FIRST_BYTE 0x100000u
#define LAST_BYTE 0x800000u
/* a byte: 12 + 3 * WAIT cycles a bit, looked at in its middle; 256 and more: nothing came for some 40 ms */
#define WAIT ((CYC - 12) / 3)
static __attribute__((noinline)) u32 recv(void) {
    u32 t, k, d, w = 300000; volatile u32 *p = &IO[0];
    __asm__ volatile("1: lw %0, 0(%4)\n andi %0, %0, 128\n beqz %0, 5f\n addi %3, %3, -1\n bnez %3, 1b\n li %0, 256\n j 4f\n5: li %1, 10\n li %2, %5\n j 3f\n2: lw %2, 0(%4)\n andi %2, %2, 128\n srli %0, %0, 1\n or %0, %0, %2\n li %2, %6\n"
                     "3: addi %2, %2, -1\n bnez %2, 3b\n addi %1, %1, -1\n bnez %1, 2b\n4:" : "=&r"(t), "=&r"(k), "=&r"(d), "+r"(w) : "r"(p), "i"(WAIT / 4), "i"(WAIT));
    return t;
}
static u32 late;
static u32 word(void) { u32 v = 0; for (int b = 0; b < 4; b++) { u32 x = recv(); late |= x & 256; v = v << 8 | (x & 255); } return v; }
static u32 one(u32 v) { flash_cs(0); u32 r = flash_xfer(v); flash_cs(1); return r; }
static u32 state(void) { return one(0x05000000) & 255; }             /* bit 0: at work, bit 1: writing is allowed */
static void cmd(u32 c) { flash_cs(0); flash_byte(c); flash_cs(1); }
static u32 allow(void) { cmd(6); return state() >> 1 & 1; }
static u32 ready(void) { u32 n = 0; while (state() & 1) n++; return n; }           /* how often it had to ask */
int main(void) {
    static u32 buf[64];
    flash_cs(1); one(0xFFFFFFFF);
    u32 w = allow(), id = one(0x9F000000), st = state(), n = 0; cmd(4);
    u32 f = status() >> 31;
    for (int i = 0; i < 48; i++, f ^= 1) while (status() >> 31 == f) if (i >= 32) n += 1 - (state() & 1);                /* (the PC changes its rate meanwhile) */
    P4("wel "); hex(w); hex(id); hex(st); hex(n); nl();
    if (!w) for (;;);
    u32 got = 0, er = 0, pr = 0;                                         /* pages of this sector that are written */
    for (;;) {
        while (recv() != 0x5A);
        late = 0; u32 at = word(), sum = at;
        for (int i = 0; i < 64 && !late; i++) { buf[i] = word(); sum = (sum << 5 | sum >> 27) + buf[i]; }
        u32 s = ~word();
        if (late || sum != s) continue;
        if (at == 1) { P4("got "); hex(got); hex(er); hex(pr); nl(); continue; }
        if (at == 2) break;
        if (at < FIRST_BYTE || at >= LAST_BYTE) continue;
        if (at & 1) { at &= ~4095u; got = pr = 0; if (allow()) { one(0x20000000 | at); er = ready(); P4("er  "); nl(); } continue; }
        if (!allow()) continue;
        flash_cs(0); flash_xfer(0x02000000 | at); for (int i = 0; i < 64; i++) IO[130] = buf[i];
        (void)IO[130]; flash_cs(1); pr += ready(); got |= 1u << (at >> 8 & 15);
    }
    P4("done"); nl();
    for (;;);
}
