/* A program of more than 16 KB: the loader brings the first 16384 bytes, crt.S reads the rest (docs/cpu-guide.md). It checks 8192 words that lie behind them, and
   runs a function that lies there too: "big 00002000 bad 00000000 far 00000000". Build: RVP=1 MAXB=57344 mk.sh bigprog.c OUT.hex */
#include "../gpu.h"
#define UN 180
#include "../uart.h"

#define N 8192
__asm__(".section .rodata\n .balign 4\n .globl big\nbig:\n .set i, 0\n .rept 8192\n .word (i * 0x9E3779B1) & 0xFFFFFFFF\n .set i, i + 1\n .endr\n .previous");
extern const u32 big[N];
/* in .data: behind the table */
static __attribute__((section(".data.far"), noinline)) u32 far(u32 v) { return v ^ 0x5A5A5A5Au; }

int main(void) {
    for (u32 turn = 0;; turn++) {
        u32 bad = 0, want = 0;
        for (u32 i = 0; i < N; i++, want += 0x9E3779B1u) bad += big[i] != want;
        P4("big "); hex(N); P4(" bad"); hex(bad); P4(" far"); hex(far(turn) ^ turn ^ 0x5A5A5A5Au); nl();
        IO[133] = turn;
        for (u32 i = 0; i < 3000000; i++) __asm__ volatile("");
    }
}
