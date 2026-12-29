/* A first program for the chip's RISC-V: the line, the memory, the GPU's side of the memory (a burst of the command block), the status */
#define IO ((volatile unsigned *)0xF8000000u)
static inline unsigned cycle(void) { unsigned c; __asm__ volatile("csrr %0, mcycle" : "=r"(c)); return c; }
static void putc_(char c) {
    unsigned f = (unsigned)c << 1 | 0x200, t = cycle();
    for (int i = 0; i < 10; i++) { IO[132] = f >> i & 1; t += 800000000u / 115200u; while ((int)(cycle() - t) < 0); }
}
static void puts_(const char *s) { while (*s) putc_(*s++); }
static volatile unsigned mem[16];
int main(void) {
    for (int i = 0; i < 16; i++) mem[i] = 0x1234u * i + 7;
    unsigned bad = 0;
    for (int i = 0; i < 16; i++) bad += mem[i] != 0x1234u * i + 7;
    IO[133] = bad ? 63 : 1;                                    /* lamps: the CPU's own memory */
    /* 8 words into the SDRAM by the command block, then read them as the CPU's data */
    IO[128] = 0x100000 / 4;                                    /* the word address */
    for (int i = 0; i < 8; i++) IO[64 + i] = 0xC0DE0000u + i;       /* the eighth starts the burst */
    (void)IO[0];                                               /* (waits until it is done) */
    volatile unsigned *g = (volatile unsigned *)0x100000u;
    for (int i = 0; i < 8; i++) bad += g[i] != 0xC0DE0000u + i;
    IO[133] = bad ? 63 : 2;
    for (;;) { puts_(bad ? "AE350 NG\n" : "AE350 OK\n"); for (unsigned t = cycle(); cycle() - t < 800000000u;); }
}
