/* An MMD model with toon light and an outline, turning, at 640 x 480: about 20 thousand triangles. The model is not in the repository: toonmesh.py turns a .pmd or .pmx file into toon_data.h and
   model.blob, which the program takes over the serial line after it has started. The GPU does everything a frame needs (toon_vs.s, toon_setup.s, toon_ps.s: made from shaders/toon.cpp); the CPU gives it the turn: 16 numbers.
   What makes it faster than model.c (docs/toon-20k.md): the vertices stay in the chip's vertex memory (launches in turn: some vertices, the pairs that have all of theirs), the records are made in
   the shared memory, and a triangle seen from behind is not thrown away but is the outline, so nothing is gone through twice. */
#include "toon_data.h"                  /* NVERT, NQUAD, NREC, NLAUNCH, INK_U, INK_V, ZOFF, ZFAC, WX, WY, WCOLS, WROWS: the part of the screen that is drawn, in tiles; around it the background stays */
#define FRAME1 0x40000u
#include "common.h"
#include "toon_gpu.h"
#define TEX_AT 0x80000u
#define YTAB 0x88000u
#define PS_AT 0x90000u
#define VS_AT 0x90800u
#define SETUP_AT 0x91000u
#define LIST 0x92000u                   /* 24 words a launch */
#define VERT 0x94008u                   /* a vertex: 8 words */
#define PAIR 0xBC008u                   /* a pair: 16 words, 8 with SREC = 2 (P8) */
#if defined SREC && SREC >= 2             /* (dmem_sd.sv: hin) */
#define P8 1
#else
#define P8 0
#endif
#define PW (P8 ? 8 : 16)
#define RECS 0xF8000u                   /* a record: 32 words; the pairs', then their second ones (shaders/toon.cpp) */
/* SHADOW=1 (toonmesh.py): the model's shadow on itself. In every frame a map of depths is drawn from the light, of a coarse model (toon_light_*), and the vertex program looks into it (toon_vs_shadow.s) */
#ifdef LNQUAD
#define LPS_AT 0x90400u
#define LVS_AT 0x90C00u
#define LSETUP_AT 0x91800u
#define LLIST 0x93000u
#define MAP 0x178000u                   /* 128 x 64 texels of 16 bits, 512 words a row, the model lies on its side in it (more of a row is in the data cache at once); its address is in shaders/toon.cpp */
#define LVERT 0x188008u                 /* 8 words */
#define LPAIR 0x1A0008u                 /* 16 words, or 8; 2 of them used */
#define LYTAB 0x1D0000u
#define LRECS RECS                      /* (the map is there before the picture's records are made) */
#define LWORDS (((LNLAUNCH + 7u) & ~7u) + ((LNVERT * 3 + 7u) & ~7u) + ((LNQUAD * 2 + 7u) & ~7u))
#define LSIZE (1u << 17 | 1u << 16 | 63 << 8 | 1)
_Static_assert(RECS + 32 * NREC <= MAP && LNQUAD <= 12284 && LNVERT <= 12284 && LNLAUNCH <= 170, "no room for the shadow");
#else
#define LWORDS 0
#endif
#define FAR(w) (0x400000u | (w) * 2)
#define CLEAR 0xBDD8
#ifndef OUTLINE
#define OUTLINE 22                      /* the outline's width, 1/16 pixel */
#endif
#define LINES (WY + WROWS * 64 > H ? H - WY : WROWS * 64)
#define SIZE (1u << 17 | 1u << 16 | ((LINES - 1) & 63) << 8 | (WROWS - 1) << 4 | (WCOLS - 1))
#define NOLINES 0x80007FFFu
#define ONE 256

/* the model as toonmesh.py wrote it; it comes to where the records will be, and is brought into the shaders' form when all of it is there (between two bytes of the line there is no time for that) */
#define STAGE RECS
#define WORDS (((NLAUNCH + 7u) & ~7u) + ((NVERT * 4 + 7u) & ~7u) + ((NQUAD * 7 + 7u) & ~7u) + 32768 + LWORDS)
#ifdef HOST
static const u32 *from = mem + STAGE;
#else
static const u32 *from = (const u32 *)(STAGE * 4);
static __attribute__((noinline)) u32 recv(void) {       /* a byte from the serial line (model.c) */
    u32 w = 0, t, n, d; volatile u32 *p = &IO[0];
    __asm__ volatile("1: lw %1, 0(%4)\n andi %1, %1, 128\n bnez %1, 1b\n li %2, 10\n li %3, 90\n j 3f\n2: lw %3, 0(%4)\n andi %3, %3, 128\n srli %1, %1, 1\n or %1, %1, %3\n li %3, 179\n"
                     "3: addi %3, %3, -1\n bnez %3, 3b\n addi %2, %2, -1\n bnez %2, 2b" : "=r"(w), "=&r"(t), "=&r"(n), "=&r"(d) : "r"(p));
    return t;
}
static void receive(u32 at, u32 n) {    /* n words (a multiple of 8), highest byte first */
    for (u32 i = 0; i < n; i += 8) {
        u32 w[8];
#ifdef FLASH                             /* the loader (boot.S) left the flash reading: the model follows the program */
        for (int k = 0; k < 8; k++) w[k] = flash_next();
#else
        for (int k = 0; k < 8; k++) { u32 v = 0; for (int b = 0; b < 4; b++) v = v << 8 | recv(); w[k] = v; }
#endif
        burst(at + i, w);
    }
}
#endif
static u32 next(void) { return *from++; }

static u32 fb(u32 b) { return itof((int)(b & 255) - 128); }
static int s16(u32 v) { return (int)(v << 16) >> 16; }
static void zero(u32 *w) { for (int i = 0; i < 8; i++) ((volatile u32 *)w)[i] = 0; }      /* (without volatile the compiler asks for a memset, which is not there) */
#ifdef LNQUAD
static u32 lights[LNLAUNCH];
static void load_light(void) {
    u32 w[8], n; zero(w);
    for (n = 0; n < ((LNLAUNCH + 7u) & ~7u); n++) { u32 v = next(); if (n < LNLAUNCH) lights[n] = v; }
    for (n = 0; n < LNVERT; n++) { for (int i = 0; i < 3; i++) w[i] = next(); burst(LVERT + n * 8, w); }
    for (n = LNVERT * 3; n & 7; n++) next();
    for (w[2] = 0, n = 0; n < LNQUAD; n++) { w[0] = next(); w[1] = next(); burst(LPAIR + n * PW, w); }
    for (n = 0; n < LNLAUNCH; n++) {
        u32 at = LLIST + 24 * n, set = lights[n] >> 31, k = lights[n] >> 16 & 0x7FFF, a = lights[n] & 0xFFFF, h[8] = {n == LNLAUNCH - 1 ? 3 : 2, k | (set ? 2 * k | P8 << 14 : k) << 16, LRECS, set ? LPAIR + PW * a - 8 : LVERT + 8 * a - 8, LRECS + 32 * a, LRECS, set ? LSETUP_AT : LVS_AT, 0};
        u32 c[8]; zero(c); c[0] = FAR(LYTAB + a); burst(at, h); if (set) { burst(at + 8, c); c[0] = 0; burst(at + 16, c); }
    }
}
#endif
static void load(u32 *launch) {
    u32 w[8], n;
    for (n = 0; n < ((NLAUNCH + 7u) & ~7u); n++) { u32 v = next(); if (n < NLAUNCH) launch[n] = v; }
    for (n = 0; n < NVERT; n++) {                                       /* a vertex: place, normal, the outline's limit */
        for (int i = 0; i < 3; i++) w[i] = next();
        u32 v = next(); w[3] = fb(v); w[4] = fb(v >> 8); w[5] = fb(v >> 16); w[6] = itof(v >> 24); w[7] = 0; burst(VERT + n * 8, w);
    }
    for (n = NVERT * 4; n & 7; n++) next();
    for (n = 0; n < NQUAD; n++) {                                       /* a pair: its corners, u and v at the first and from there to the others, kind */
        u32 c[4]; w[0] = next(); w[1] = next(); for (int i = 0; i < 4; i++) c[i] = next();
        int u0 = s16(c[0]), v0 = s16(c[0] >> 16);
#if P8
        for (int i = 1; i < 4; i++) c[i] = (c[i] - u0 & 0xFFFF) | ((c[i] >> 16) - v0) << 16;       /* (less than 128 texels) */
        u32 f = next(); w[2] = c[1]; w[3] = itof(u0); w[4] = c[2]; w[5] = c[3]; w[6] = itof(v0); w[7] = f & 3 ^ 1 | (f > 3) << 2 | f >> 2 << 3; burst(PAIR + n * 8, w);
#else
        u32 d[8];
        for (int i = 1; i < 4; i++) { d[2 * i] = itof(s16(c[i]) - u0); d[2 * i + 1] = itof(s16(c[i] >> 16) - v0); }
        u32 u = itof(u0), v = itof(v0), f = next();                     /* (where the setup program wants them: shaders/toon.cpp) */
        w[2] = d[2]; w[3] = u; w[4] = d[3]; w[5] = d[4]; w[6] = v; w[7] = d[5]; burst(PAIR + n * 16, w);
        w[0] = d[6]; w[1] = d[7]; w[2] = f & 3 ^ 1 | (f > 3) << 2; w[3] = f >> 2; w[4] = u; w[5] = w[6] = 0; w[7] = v; burst(PAIR + n * 16 + 8, w);
#endif
    }
    for (n = NQUAD * 7; n & 7; n++) next();
    for (n = 0; n < 32768; n += 8) { for (int i = 0; i < 8; i++) w[i] = next(); burst(TEX_AT + n, w); }
#ifdef LNQUAD
    load_light();
#endif
    for (int i = 0; i < 8; i++) w[i] = NOLINES;
    for (n = 0; n < NREC; n += 8) burst(YTAB + n, w);
}
static void put_program(u32 at, const u32 *p, u32 n) { for (u32 i = 0; i < n; i += 8) { u32 w[8]; for (u32 j = 0; j < 8; j++) w[j] = i + j < n ? p[i + j] : 0; burst(at + i, w); } }
static void background(void) { u32 w[8]; for (int i = 0; i < 8; i++) w[i] = CLEAR | (u32)CLEAR << 16; for (u32 a = 0; a < H * 512; a += 8) { burst(a, w); burst(FRAME1 + a, w); } }
/* the launches: what does not change from frame to frame */
static void lists(const u32 *launch) {
    Recip one = recip(1);
    for (u32 l = 0; l < NLAUNCH; l++) {
        u32 at = LIST + 24 * l, set = launch[l] >> 31, n = launch[l] >> 16 & 0x7FFF, a = launch[l] & 0xFFFF; u32 w[8], k[8]; zero(w); zero(k);
        w[0] = l == NLAUNCH - 1 ? 3 : 2; w[1] = n | (set ? 2 * n | P8 << 14 : n) << 16; w[2] = w[5] = RECS;
        w[3] = set ? PAIR + PW * a - 8 : VERT + 8 * a - 8; w[4] = RECS + 32 * a; w[6] = set ? SETUP_AT : VS_AT;
        burst(at, w);
        if (set) {
            k[0] = FAR(YTAB + a); k[1] = FAR(RECS); k[2] = over(INK_U, &one); k[3] = over(INK_V, &one); k[4] = FAR(YTAB); burst(at + 8, k);
            for (int i = 0; i < 5; i++) k[i] = 0; burst(at + 16, k);
        }
    }
}
/* the turn, into every launch of vertices: C[16 ..] (toon_vs.s) */
static void turn(u32 frame, const u32 *launch) {
    int ca = isin(frame + 64), sa = isin(frame); Recip one = recip(16384), d = recip(127 * 256), l = recip(16384 * 4);
    /* the light: from above, the left and the front, (-.45, .7, -.55) before the turn */
    int lx = -115, ly = 179, lz = -141;
    u32 a[8] = {itof(9), over(ca, &one), over(-sa, &one), over(sa, &one), itof((W / 2 - WX) * 16), itof(8960), itof((H / 2 - WY) * 16), itof(-8960)};
    u32 b[8] = {ZOFF, ZFAC, over(lx * ca - lz * sa, &l), over(ly * 16384, &l), over(lx * sa + lz * ca, &l), over(OUTLINE * 256, &d), over(-OUTLINE * 256, &d), 0};
#ifdef LNQUAD
    /* the light from 45 degrees above, so that across the map is (-lx, ly, -lz) and down (-lz, 0, lx), and the depth -(lx, ly, lz) */
    ly = 182; int px = lx * ca - lz * sa, pz = lx * sa + lz * ca, mx = (px >> 6) * LSCALE, mz = (pz >> 6) * LSCALE; Recip t = recip(65536); l = recip(16384);      /* LSCALE / 4096 texels a unit */
    a[0] = over(LSCALE * 16, &t); b[2] = over(px, &l); b[3] = itof(ly); b[4] = over(pz, &l); b[6] = over(15, &t);       /* (15 / 65536 a step of a normal's 127: .03) */
    u32 g[8] = {itof(512), over(mx, &t), over(-mz, &t), itof(1024), over(-mz, &t), over(-mx, &t), over(ly * LSCALE * 256, &t), itof(13)}, h[8] = {over(-pz, &l), over(-px, &l), itof(-ly), 0, 0, 0, 0, 0};
    for (u32 i = 0; i < LNLAUNCH; i++) if (!(lights[i] >> 31)) { burst(LLIST + 24 * i + 8, g); h[7] = 0xC000 + (lights[i] & 511) * 8; burst(LLIST + 24 * i + 16, h); }
#endif
    for (u32 i = 0; i < NLAUNCH; i++) if (!(launch[i] >> 31)) { burst(LIST + 24 * i + 8, a); b[7] = 0xC000 + (launch[i] & 511) * 8; burst(LIST + 24 * i + 16, b); }
}
static u32 launch[NLAUNCH];

#ifdef HOST
/* toon_host FRAME BLOB OUT: the SDRAM as the program leaves it before the GPU starts */
int main(int argc, char **argv) {
    FILE *in = fopen(argv[2], "rb"); for (u32 i = 0; i < WORDS; i++) { u32 v = 0; for (int b = 0; b < 4; b++) v = v << 8 | (getc(in) & 255); mem[STAGE + i] = v; }
    fclose(in); load(launch); put_program(PS_AT, toon_ps, sizeof toon_ps / 4); put_program(VS_AT, toon_vs, sizeof toon_vs / 4); put_program(SETUP_AT, toon_setup, sizeof toon_setup / 4);
#ifdef LNQUAD
    put_program(LPS_AT, toon_light_ps, sizeof toon_light_ps / 4); put_program(LVS_AT, toon_light_vs, sizeof toon_light_vs / 4); put_program(LSETUP_AT, toon_light_setup, sizeof toon_light_setup / 4);
#endif
    background(); lists(launch); turn(strtoul(argv[1], 0, 0), launch);
    FILE *f = fopen(argv[3], "wb"); fwrite(mem, 4, 1 << 21, f); fclose(f); printf("%u %u %u %u %u %u %u\n", NLAUNCH, NQUAD, NREC, WX, WY, LINES, SIZE); return 0;
}
#else
int main(void) {
    u32 back = FRAME1, frame = 0;
#ifndef PRELOADED                        /* (an emulator that has put the model there) */
    P4("load"); nl();
#ifndef FLASH
    for (u32 m = 0; m != 0x253;) m = (m << 8 | recv()) & 0xFFFF;
#endif
    receive(STAGE, WORDS);
#ifdef FLASH
    flash_cs(1);
#endif
#endif
    load(launch); put_program(PS_AT, toon_ps, sizeof toon_ps / 4); put_program(VS_AT, toon_vs, sizeof toon_vs / 4); put_program(SETUP_AT, toon_setup, sizeof toon_setup / 4);
#ifdef LNQUAD
    put_program(LPS_AT, toon_light_ps, sizeof toon_light_ps / 4); put_program(LVS_AT, toon_light_vs, sizeof toon_light_vs / 4); put_program(LSETUP_AT, toon_light_setup, sizeof toon_light_setup / 4);
#endif
    background(); lists(launch);
#ifdef SREC                                                             /* the numbers that shorter records do not have: 16 for each kind, after the 16 of a launch */
    wait_idle(); reg(0, 5);
    for (u32 i = 0; i < 64; i++) reg(12, i == 16 + 9 || i == 48 + 9 ? 0x3F800000 : i == 32 + 9 ? 0xBF800000 : i == 48 + 3 ? itof(INK_U) : i == 48 + 6 ? itof(INK_V) : 0);
#endif
    P4("toon"); nl();
    for (;;) {
        u32 f0;
#ifndef NOWAIT                                                          /* (NOWAIT: as fast as it goes, both frames are drawn whatever is on the screen) */
        while (!(status() & 64) == !back);                              /* the frame to draw into is not on the screen any more */
#endif
        f0 = status(); wait_idle(); turn(frame, launch);
#ifdef LNQUAD
        reg(0, 0); ctrl(7, LLIST); while (!(status() & DONE));
        program(LPS_AT); reg(0, 5); reg(2, LSIZE); reg(23, 0x7FFF); reg(28, MAP); reg(29, LRECS); reg(31, LYTAB);
        reg(1, 4); wait_idle(); reg(1, LNQUAD << 16 | 0x10); reg(1, 8); wait_idle();
#endif
        reg(0, 0); ctrl(7, LIST); while (!(status() & DONE));
        program(PS_AT); reg(0, 5); reg(2, SIZE);
        reg(26, TEX_AT); reg(27, 0x88); reg(24, 0); reg(23, CLEAR); reg(28, back + WY * 512 + WX / 2); reg(29, RECS); reg(31, YTAB);
        reg(1, 4); wait_idle(); reg(1, NREC << 16 | 0x10); reg(1, 8); wait_idle();
        IO[133] = frame;
#ifdef NOWAIT
        f0 = status() ^ 0x80000000u;
#endif
        show(back, f0, frame, NQUAD);
        if (!(frame & 63)) { put4('f'); hex(frame); hex(NQUAD); nl(); }
        back ^= FRAME1; frame++;
    }
}
#endif
