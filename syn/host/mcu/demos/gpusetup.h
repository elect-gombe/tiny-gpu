/* The demos whose triangles the GPU makes: compute shaders write the records, knot_ps.s draws them. A demo gives, before it includes this: NAME4, CLEAR, NPROG,
   NLAUNCH, NPAIR; and after it: texel(x, y), programs[NPROG] (their words and how many), launches[NLAUNCH] (which program, how many threads), setup(),
   prepare(frame, c) (writes the frame's data and the launches' constants 16 .. 31), cpu_pairs(frame) (the pairs the CPU makes itself, from pair 0 on) */
#include "raster.h"

/* SDRAM words. What the GPU's programs reach is at 0x140000 and above (their addresses are in the programs, in 16-bit halves: 0x400000 | word * 2) */
#define LIST 0x101800u                  /* launch descriptors of 24 words */
#ifndef DATA_AT
#define DATA_AT 0x140000u               /* what the CPU gives the shaders */
#endif
#ifndef RREC
#define RREC 0x150000u                  /* records */
#define YTAB 0x172000u
#endif
#define NOLINES 0x80007FFFu

typedef struct { const u32 *w; u32 n; } Program;
typedef struct { u32 prog, threads; } Launch;
static const Program programs[NPROG];
static Launch launches[NLAUNCH];          /* setup() may fill them */
static void setup(void);
static void prepare(u32 frame, u32 c[NLAUNCH][16]);
static void cpu_pairs(u32 frame);

static void make(u32 frame, u32 c[NLAUNCH][16]) {
    for (int l = 0; l < NLAUNCH; l++) for (int i = 0; i < 16; i++) c[l][i] = 0;
    prepare(frame, c);
}
#define PROG_WORDS(k) (PROG_AT + 0x800u * ((k) + 1))

#ifdef HOST
/* NAME_host FRAME: NPAIR; the launches (their number; program, threads, 16 constants each); SDRAM from 0x140000 to 0x174000; the texture's 4096 words; the background */
int main(int argc, char **argv) {
    u32 frame = strtoul(argv[1], 0, 0), c[NLAUNCH][16];
    setup(); make_texture(); for (u32 i = 0; i < NPAIR; i++) mem[YTAB + i] = NOLINES;
    make(frame, c); cpu_pairs(frame);
    printf("%x\n%x\n", NPAIR, NLAUNCH);
    for (int l = 0; l < NLAUNCH; l++) { printf("%x\n%x\n", launches[l].prog, launches[l].threads); for (int i = 0; i < 16; i++) printf("%x\n", c[l][i]); }
    for (u32 i = 0; i < 0x34000; i++) printf("%x\n", mem[0x140000 + i]);
    for (u32 i = 0; i < 4096; i++) printf("%x\n", mem[TEX_AT + i]);
    printf("%x\n", CLEAR);
    return 0;
}
#else
int main(void) {
    u32 back = FRAME1, frame = 0;
    for (u32 k = 0; k < NPROG + 1; k++) {                                   /* program 0 of the SDRAM: the pixel shader */
        const u32 *p = k ? programs[k - 1].w : knot_ps; u32 n = k ? programs[k - 1].n : sizeof knot_ps / 4, at = k ? PROG_WORDS(k - 1) : PROG_AT;
        for (u32 i = 0; i < n; i += 8) { u32 w[8]; for (u32 j = 0; j < 8; j++) w[j] = i + j < n ? p[i + j] : 0; burst(at + i, w); }
    }
    make_texture(); setup();
    P4(NAME4); nl();
    for (;;) {
        u32 f0, c[NLAUNCH][16];
        while (!(status() & 64) == !back);                                  /* the frame to draw into is not on the screen any more */
        f0 = status(); wait_idle();
        make(frame, c);
        for (int l = 0; l < NLAUNCH; l++) {
            u32 d[8] = {l == NLAUNCH - 1 ? 3 : 2, launches[l].threads, DATA_AT, DATA_AT, DATA_AT, DATA_AT, PROG_WORDS(launches[l].prog), 0};
            burst(LIST + 24 * l, d); burst(LIST + 24 * l + 8, c[l]); burst(LIST + 24 * l + 16, c[l] + 8);
        }
        reg(0, 0); ctrl(7, LIST);                                           /* the GPU makes its records ... */
        cpu_pairs(frame);                                                   /* ... while the CPU makes its own */
        while (!(status() & DONE));
        program(PROG_AT); frame_regs(back, RREC, YTAB); reg(1, 4); wait_idle(); reg(1, NPAIR << 16 | 0x10); reg(1, 8);
        wait_idle();
        IO[133] = frame;                                                    /* (LEDs; and rvprof.c counts frames by it) */
        show(back, f0, frame, NPAIR);
        if (!(frame & 63)) { put4('f'); hex(frame); hex(NPAIR); nl(); }
        back ^= FRAME1; frame++;
    }
}
#endif
