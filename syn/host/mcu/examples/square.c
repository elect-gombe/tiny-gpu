/* A compute program on the GPU, started and checked by the CPU (docs/gpu-guide.md, docs/cpu-guide.md). On the serial line, for each length: "sq  n wrong" */
#include "../gpu.h"
#define UN 180
#define SDELAY 179
#include "../uart.h"
#include "square_gpu.h"
#define PROG 0x100000u                          /* SDRAM word addresses: the program (a multiple of 1024), */
#define LIST 0x101000u                          /* the launch descriptor, */
#define OUT  0x102000u                          /* what the program writes (both a multiple of 8) */
#define MEM(w) ((volatile u32 *)((w) * 4))      /* the CPU's addresses count bytes */
static void flush(u32 word, u32 n) { for (u32 i = 0; i < n + 8; i += 8) MEM(0x10000000u | (word + i))[0] = 0; }   /* byte address bit 30: the line goes back to the SDRAM and is dropped */
static u32 run(u32 n, u32 k) {
    u32 w[8] = {3, n, OUT, OUT, OUT, OUT, PROG, 0};     /* 3: the last descriptor, and 16 constants follow it; threads; regions 0 .. 3; the program */
    static u32 c[8]; static const u32 z[8] = {0}; c[0] = k;     /* constants 16 .. 23, 24 .. 31 (static: there is no memset) */
    for (u32 i = 0; i <= n + 3; i++) MEM(OUT)[i] = 0xFFFFFFFF;
    flush(OUT, n + 4);
    burst(LIST, w); burst(LIST + 8, c); burst(LIST + 16, z); run_list(LIST);
    u32 wrong = 0; for (u32 i = 0; i < n; i++) wrong += MEM(OUT)[i] != i * i + k;
    u32 all = (n + 3) & ~3u;                            /* whole blocks run: threads n .. all - 1 as well (docs/gpu-guide.md) */
    return wrong + (MEM(OUT)[all] != 0xFFFFFFFF);       /* and nothing behind them */
}
int main(void) {
    u32 code[8];
    for (u32 k = 0; k < sizeof square_gpu / 4; k += 8) {        /* the program, a burst of 8 words at a time */
        for (u32 i = 0; i < 8; i++) code[i] = k + i < sizeof square_gpu / 4 ? square_gpu[k + i] : 0;
        burst(PROG + k, code);
    }
    for (;;) {
        static const u32 len[4] = {16, 7, 256, 1020};
        for (int i = 0; i < 4; i++) { P4("sq  "); hex(len[i]); hex(run(len[i], 1000 * i)); nl(); }
        for (volatile int i = 0; i < 3000000; i++);
    }
}
