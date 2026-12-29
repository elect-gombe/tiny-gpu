/* rvprof PROGRAM.bin FRAMES OUT: runs a program of rv_pipe.sv on the computer and counts its cycles by address (demos/demo.py prof).
   The timing is rv_pipe's: 1 cycle an instruction; a taken branch or jump 1 more; 1 more when a load's, multiply's or shift's result
   is used by the next instruction; a cache of 4 KB for code and one for data, 64 sets of two lines of 32 bytes each, the data's written back. What the SDRAM costs is a guess that the board's time is to confirm:
   FILL cycles a line that is not there, WB more for a changed line that leaves, BURST for a write of 8 words past the cache.
   The GPU is taken as always done. A frame ends where the program writes the LEDs; counting starts after the first such write (what comes before is setup). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define FILL 20
#define WB 14
#define BURST 14
#define BASE 0x7F0000u
static uint32_t mem[1 << 21], x[32], buf[8], burst_at, tag[2][128];
static int valid[2][128], dirty[2][128], turn, counting, shown;
typedef uint32_t u32;
static unsigned long long cyc[1 << 14], ins[1 << 14], imiss[1 << 14], dmiss[1 << 14], io_bursts[1 << 14];
static int find(int d, uint32_t l) { uint32_t i = (l & 63) * 2; return valid[d][i] && tag[d][i] == l ? (int)i : valid[d][i + 1] && tag[d][i + 1] == l ? (int)i + 1 : -1; }
static int cache(uint32_t a, int write, int d) {           /* d: 0 code, 1 data -> cycles lost */
    uint32_t l = a >> 5; int c = 0, i = find(d, l);
    if (i < 0) {
        i = (l & 63) * 2 + turn; turn ^= 1; c = FILL + (d && valid[d][i] && dirty[d][i] ? WB : 0);
        if (!d) { int j = find(1, l); c += 2; if (j >= 0 && dirty[1][j]) { c += WB; valid[1][j] = 0; } }      /* code is looked for among the data first */
        valid[d][i] = 1; dirty[d][i] = 0; tag[d][i] = l;
    }
    if (write && !dirty[1][i]) { dirty[1][i] = 1; if (l >> 11 == BASE >> 16) valid[0][i & ~1] = valid[0][i | 1] = 0; }
    return c;
}
int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb"); size_t got = fread((char *)mem + BASE, 1, 1 << 16, f); fclose(f); (void)got;
    int frames = atoi(argv[2]), frame = 0; uint32_t pc = BASE; int hazard = 0; unsigned long long n = 0, field = 0;
    while (frame <= frames) {
        uint32_t k = ((pc - BASE) >> 2) & 16383, w = mem[pc >> 2], op = w & 127, rd = w >> 7 & 31, fn = w >> 12 & 7, r1 = w >> 15 & 31, r2 = w >> 20 & 31, a = x[r1], b = x[r2], v = 0, next = pc + 4;
        int c = 1, m = cache(pc, 0, 0), wr = 0, late = 0; int32_t I = (int32_t)w >> 20;
        if (m) { c += m; if (counting) imiss[k]++; }
        if (hazard && ((hazard == (int)r1 && op != 0x37 && op != 0x17 && op != 0x6F) || (hazard == (int)r2 && (op == 0x33 || op == 0x23 || op == 0x63)))) c++;
        if (++n > 4000000000ull) { fprintf(stderr, "does not end, pc %x\n", pc); return 1; }
        switch (op) {
        case 0x33: case 0x13: {
            uint32_t y = op == 0x33 ? b : (uint32_t)I; int alt = w >> 30 & 1; wr = 1;
            if (op == 0x33 && w >> 25 == 1) { late = 1; v = fn == 0 ? a * y : fn == 1 ? (uint32_t)((int64_t)(int32_t)a * (int32_t)y >> 32) : fn == 2 ? (uint32_t)((int64_t)(int32_t)a * (uint64_t)y >> 32) : (uint32_t)((uint64_t)a * y >> 32); break; }
            switch (fn) {
            case 0: v = op == 0x33 && alt ? a - y : a + y; break; case 1: v = a << (y & 31); late = 1; break; case 2: v = (int32_t)a < (int32_t)y; break; case 3: v = a < y; break;
            case 4: v = a ^ y; break; case 5: v = alt ? (uint32_t)((int32_t)a >> (y & 31)) : a >> (y & 31); late = 1; break; case 6: v = a | y; break; default: v = a & y;
            }
            break; }
        case 0x37: v = w & 0xFFFFF000u; wr = 1; break;
        case 0x17: v = (w & 0xFFFFF000u) + pc; wr = 1; break;
        case 0x03: {
            uint32_t A = a + I; wr = 1; late = 1;
            if (A >> 31) { int r = (A & 0x7FFFFFFF) >> 2; field++; v = r == 0 ? 32u | 128u | (u32)shown << 6 | ((u32)(field >> 1 & 1) << 31) : 0; }
            else { m = cache(A, 0, 1); if (m) { c += m; if (counting) dmiss[k]++; } v = mem[(A & 0x7FFFFF) >> 2] >> 8 * (A & 3);
                   if ((fn & 3) == 0) v = fn & 4 ? v & 255 : (uint32_t)(int8_t)v; else if ((fn & 3) == 1) v = fn & 4 ? v & 65535 : (uint32_t)(int16_t)v; }
            break; }
        case 0x23: {
            uint32_t A = a + (((int32_t)w >> 25) << 5 | (int)rd);
            if (A >> 31) {
                int r = (A & 0x7FFFFFFF) >> 2;
                if (r >= 64 && r < 72) { buf[r - 64] = b; if (r == 71) { memcpy(&mem[burst_at & 0x1FFFFF], buf, 32); c += BURST; if (counting) io_bursts[k]++; } }
                else if (r == 128) burst_at = b;
                else if (r == 133) { frame++; counting = frame >= 1; }
                else if (r == 134) shown = (b & 31) != 0;              /* status bit 6: the second frame is on the screen */
            } else if (A >> 30) { int i = find(1, (A & 0x3FFFFFFF) >> 5); if (i >= 0) { if (dirty[1][i]) c += WB; valid[1][i] = 0; } }
            else { uint32_t mask = (fn == 0 ? 255u : fn == 1 ? 65535u : ~0u) << 8 * (A & 3); m = cache(A, 1, 1); if (m) { c += m; if (counting) dmiss[k]++; } mem[A >> 2] = (mem[A >> 2] & ~mask) | (b << 8 * (A & 3) & mask); }
            break; }
        case 0x63: {
            int t = fn == 0 ? a == b : fn == 1 ? a != b : fn == 4 ? (int32_t)a < (int32_t)b : fn == 5 ? (int32_t)a >= (int32_t)b : fn == 6 ? a < b : a >= b;
            if (t) { next = pc + ((((int32_t)w >> 31) << 12) | (w >> 7 & 1) << 11 | (w >> 25 & 63) << 5 | (w >> 8 & 15) << 1); c++; }
            break; }
        case 0x6F: v = pc + 4; wr = 1; next = pc + ((((int32_t)w >> 31) << 20) | (w & 0xFF000) | (w >> 20 & 1) << 11 | (w >> 21 & 1023) << 1); c++; break;
        case 0x67: v = pc + 4; wr = 1; next = (a + I) & ~1u; c++; break;
        default: fprintf(stderr, "no instruction %08x at %x\n", w, pc); return 1;
        }
        if (wr && rd) x[rd] = v;
        hazard = wr && late ? (int)rd : 0;
        if (counting && frame <= frames) { cyc[k] += c; ins[k]++; }
        pc = next;
    }
    f = fopen(argv[3], "w");
    for (int k = 0; k < 16384; k++) if (ins[k]) fprintf(f, "%x %llu %llu %llu %llu %llu\n", BASE + 4 * k, cyc[k], ins[k], imiss[k], dmiss[k], io_bursts[k]);
    return 0;
}
