/* An MMD model with toon light and an outline, turning, at 640 x 480: about 20 thousand triangles. The model is not in the repository: toonmesh.py turns a .pmd or .pmx file into toon_data.h and
   model.blob, which the program takes over the serial line after it has started. The GPU does everything a frame needs (toon_vs.s, toon_setup.s, toon_ps.s: made from shaders/toon.cpp); the CPU gives it the turn: 16 numbers.
   What makes it faster than model.cpp (docs/toon-20k.md): the vertices stay in the chip's vertex memory (launches in turn: some vertices, the pairs that have all of theirs), the records are made in
   the shared memory, and a triangle seen from behind is not thrown away but is the outline, so nothing is gone through twice. */
#include "toon_data.h"                  /* NVERT, NQUAD, NREC, NLAUNCH, INK_U, INK_V, ZOFF, ZFAC, WX, WY, WCOLS, WROWS: the part of the screen that is drawn, in tiles; around it the background stays */
#define FRAME1 0x40000u
#include "common.h"
#include "../gpu.hpp"
#include "../../../../shaders/toon_layout.h"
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
#define LVERT 0x188008u                 /* 8 words */
#define LPAIR 0x1A0008u                 /* 16 words, or 8; 2 of them used */
#define LYTAB 0x1D0000u
#define LRECS RECS                      /* (the map is there before the picture's records are made) */
#ifdef NBONE
#define LV 4u                           /* (the bones' word too) */
#else
#define LV 3u
#endif
#define LWORDS (((LNLAUNCH + 7u) & ~7u) + ((LNVERT * LV + 7u) & ~7u) + ((LNQUAD * 2 + 7u) & ~7u))
#define LSIZE gpu::area(2, 1, 64)
static_assert(RECS + 32 * NREC <= MAP && LNQUAD <= 12284 && LNVERT <= 12284 && LNLAUNCH <= 170, "no room for the shadow");
#else
#define LWORDS 0
#endif
/* VMD= (toonmesh.py): it dances. A frame of the motion: 4 words a bone (rotation, place); a vertex's word with its bones comes after the texture */
#ifdef NBONE
#define MOTION 0xD8000u
#define VBONES ((NVERT + 7u) & ~7u)
#define MWORDS ((NPOSE * NBONE * 4u + 7u) & ~7u)
static_assert(P8 && PAIR + 8 * NQUAD <= MOTION && MWORDS <= 0x20000u && NBONE <= 128, "no room for the motion");
#else
#define VBONES 0
#endif
#define CLEAR 0xBDD8
#ifndef OUTLINE
#define OUTLINE 22                      /* the outline's width, 1/16 pixel */
#endif
#define LINES (WY + WROWS * 64 > H ? H - WY : WROWS * 64)
#define SIZE gpu::area(WCOLS, WROWS, LINES)
#define NOLINES 0x80007FFFu
#define ONE 256

/* the model as toonmesh.py wrote it; it comes to where the records will be, and is brought into the shaders' form when all of it is there (between two bytes of the line there is no time for that) */
#define STAGE RECS
#define WORDS (((NLAUNCH + 7u) & ~7u) + ((NVERT * 4 + 7u) & ~7u) + ((NQUAD * 7 + 7u) & ~7u) + 32768 + VBONES + LWORDS)
#ifdef HOST
static const u32 *from = mem + STAGE;
#else
static const u32 *from = (const u32 *)(STAGE * 4);
static __attribute__((noinline)) u32 recv(void) {       /* a byte from the serial line (model.cpp) */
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
static const gpu::List light_list{LLIST};
static void load_light(void) {
    u32 w[8], n; zero(w);
    for (n = 0; n < ((LNLAUNCH + 7u) & ~7u); n++) { u32 v = next(); if (n < LNLAUNCH) lights[n] = v; }
    for (n = 0; n < LNVERT; n++) { for (u32 i = 0; i < LV; i++) w[i] = next(); burst(LVERT + n * 8, w); }
    for (n = LNVERT * LV; n & 7; n++) next();
    for (w[2] = w[3] = 0, n = 0; n < LNQUAD; n++) { w[0] = next(); w[1] = next(); burst(LPAIR + n * PW, w); }
    for (n = 0; n < LNLAUNCH; n++) {
        u32 set = lights[n] >> 31, k = lights[n] >> 16 & 0x7FFF, a = lights[n] & 0xFFFF, c[8]; zero(c); c[0] = gpu::far(LYTAB + a);
        light_list.put(n, {k, set ? gpu::dma(2 * k, P8) : k, {LRECS, set ? LPAIR + PW * a - 8 : LVERT + 8 * a - 8, LRECS + 32 * a, LRECS}, set ? LSETUP_AT : LVS_AT}, n == LNLAUNCH - 1);
        if (set) { light_list.constants(n, 0, c); c[0] = 0; light_list.constants(n, 1, c); }
    }
}
#endif
static void load(u32 *launch) {
    u32 w[8], n;
#ifdef NBONE
    const u32 *bones = from + (WORDS - LWORDS - VBONES);
#endif
    for (n = 0; n < ((NLAUNCH + 7u) & ~7u); n++) { u32 v = next(); if (n < NLAUNCH) launch[n] = v; }
    for (n = 0; n < NVERT; n++) {                                       /* a vertex: place, normal, the outline's limit */
        for (int i = 0; i < 3; i++) w[i] = next();
        u32 v = next(); w[3] = fb(v); w[4] = fb(v >> 8); w[5] = fb(v >> 16); w[6] = itof(v >> 24); 
#ifdef NBONE
        w[7] = bones[n];
#else
        w[7] = 0;
#endif
        burst(VERT + n * 8, w);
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
    from += VBONES;
#ifdef LNQUAD
    load_light();
#endif
    for (int i = 0; i < 8; i++) w[i] = NOLINES;
    for (n = 0; n < NREC; n += 8) burst(YTAB + n, w);
}
static const gpu::List main_list{LIST};
static void programs(void) {
    gpu::upload(PS_AT, toon_ps); gpu::upload(VS_AT, toon_vs); gpu::upload(SETUP_AT, toon_setup);
#ifdef LNQUAD
    gpu::upload(LPS_AT, toon_light_ps); gpu::upload(LVS_AT, toon_light_vs); gpu::upload(LSETUP_AT, toon_light_setup);
#endif
}
#ifdef REEL                             /* what is beside the part that is drawn */
static void beside(u32 at) {
    u32 w[8]; for (int i = 0; i < 8; i++) w[i] = CLEAR | (u32)CLEAR << 16;
    for (u32 y = 0; y < H; y++) for (u32 x = 0; x < W / 2; x += 8) if (y < WY || y >= WY + LINES || x < WX / 2 || x >= WX / 2 + WCOLS * 32) burst(at + y * 512 + x, w);
}
#endif
static void background(void) { u32 w[8]; for (int i = 0; i < 8; i++) w[i] = CLEAR | (u32)CLEAR << 16; for (u32 a = 0; a < H * 512; a += 8) { burst(a, w); burst(FRAME1 + a, w); } }
/* the launches: what does not change from frame to frame */
static void lists(const u32 *launch) {
    Recip one = recip(1);
    for (u32 l = 0; l < NLAUNCH; l++) {
        u32 set = launch[l] >> 31, n = launch[l] >> 16 & 0x7FFF, a = launch[l] & 0xFFFF, k[8]; zero(k);
        main_list.put(l, {n, set ? gpu::dma(2 * n, P8) : n, {RECS, set ? PAIR + PW * a - 8 : VERT + 8 * a - 8, RECS + 32 * a, RECS}, set ? SETUP_AT : VS_AT}, l == NLAUNCH - 1);
        if (set) {
            k[0] = gpu::far(YTAB + a); k[1] = gpu::far(RECS); k[2] = over(INK_U, &one); k[3] = over(INK_V, &one); k[4] = gpu::far(YTAB); main_list.constants(l, 0, k);
            for (int i = 0; i < 5; i++) k[i] = 0; main_list.constants(l, 1, k);
        }
    }
}
#ifdef NBONE
/* a frame's matrices: v / 2^q as a float (cut off) */
static __attribute__((noinline)) u32 flt(int v, int q) {
    if (!v) return 0;
    u32 s = v < 0 ? 1u << 31 : 0, m = v < 0 ? -v : v; int e = 158 - q;
    if (!(m >> 16)) { m <<= 16; e -= 16; } if (!(m >> 24)) { m <<= 8; e -= 8; } if (!(m >> 28)) { m <<= 4; e -= 4; } if (!(m >> 30)) { m <<= 2; e -= 2; } if (!(m >> 31)) { m <<= 1; e--; }
    return s | (u32)e << 23 | (m << 1) >> 9;
}
#ifdef HOST
#define POSES (mem + MOTION)
#else
#define POSES ((const u32 *)(MOTION * 4))
#endif
static void pose(u32 k) {
    const u32 *p = POSES + k * NBONE * 4; const int one = 1 << 27;
    for (u32 b = 0; b < NBONE; b++, p += 4) {
        int x = s16(p[0]), y = (int)p[0] >> 16, z = s16(p[1]), w = (int)p[1] >> 16, xx = x * x, yy = y * y, zz = z * z, xy = x * y, xz = x * z, yz = y * z, wx = w * x, wy = w * y, wz = w * z;      /* 1 / 2^28, their doubles 1 / 2^27 */
        u32 m[8] = {flt(one - yy - zz, 27), flt(xy - wz, 27), flt(xz + wy, 27), flt(s16(p[2]), 11), flt(xy + wz, 27), flt(one - xx - zz, 27), flt(yz - wx, 27), flt((int)p[2] >> 16, 11)}; burst(MATS + 16 * b, m);
        m[0] = flt(xz - wy, 27); m[1] = flt(yz + wx, 27); m[2] = flt(one - xx - yy, 27); m[3] = flt(s16(p[3]), 11); burst(MATS + 16 * b + 8, m);
    }
}
#endif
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
    for (u32 i = 0; i < LNLAUNCH; i++) if (!(lights[i] >> 31)) { light_list.constants(i, 0, g); h[7] = 0xC000 + (lights[i] & 511) * 8; light_list.constants(i, 1, h); }
#endif
    for (u32 i = 0; i < NLAUNCH; i++) if (!(launch[i] >> 31)) { main_list.constants(i, 0, a); b[7] = 0xC000 + (launch[i] & 511) * 8; main_list.constants(i, 1, b); }
}
static u32 launch[NLAUNCH];
#ifdef NBONE
#define SHOWN ((at ? at : NPOSE) - 1)   /* the number that the PC's model gets */
#else
#define SHOWN frame
#endif

#ifdef HOST
/* toon_host FRAME BLOB OUT: the SDRAM as the program leaves it before the GPU starts */
int main(int argc, char **argv) {
    FILE *in = fopen(argv[2], "rb"); for (u32 i = 0; i < WORDS; i++) { u32 v = 0; for (int b = 0; b < 4; b++) v = v << 8 | (getc(in) & 255); mem[STAGE + i] = v; }
#ifdef NBONE
    for (u32 i = 0; i < MWORDS; i++) { u32 v = 0; for (int b = 0; b < 4; b++) v = v << 8 | (getc(in) & 255); mem[MOTION + i] = v; }
#endif
    fclose(in); load(launch); programs(); background(); lists(launch);
#ifdef NBONE
    turn(0, launch); pose(strtoul(argv[1], 0, 0) % NPOSE);
#else
    turn(strtoul(argv[1], 0, 0), launch);
#endif
    FILE *f = fopen(argv[3], "wb"); fwrite(mem, 4, 1 << 21, f); fclose(f); printf("%u %u %u %u %u %u %u\n", NLAUNCH, NQUAD, NREC, WX, WY, LINES, SIZE); return 0;
}
#else
static gpu::Screen screen;
int main(void) {
    u32 back = FRAME1, frame = 0;
#ifdef REEL
#ifndef NBONE
#error "REEL: only the dance (VMD=)"
#endif
    { u32 w[8]; for (int i = 0; i < 8; i++) w[i] = NOLINES; for (u32 n = 0; n < NREC; n += 8) burst(YTAB + n, w); }
    beside(FRAME1);
#else
#ifndef PRELOADED                        /* (an emulator that has put the model there) */
    P4("load"); nl();
#ifndef FLASH
    for (u32 m = 0; m != 0x253;) m = (m << 8 | recv()) & 0xFFFF;
#endif
    receive(STAGE, WORDS);
#ifdef NBONE
    receive(MOTION, MWORDS);
#endif
#ifdef FLASH
    gpu::flash_end();
#endif
#endif
    load(launch); programs(); background(); lists(launch);
#endif
#ifdef SREC                                                             /* the numbers that shorter records do not have: 16 for each kind, after the 16 of a launch */
    wait_idle(); reg(gpu::MODE, gpu::RASTER);
    for (u32 i = 0; i < 64; i++) reg(gpu::TABLE, i == 16 + 9 || i == 48 + 9 ? 0x3F800000 : i == 32 + 9 ? 0xBF800000 : i == 48 + 3 ? itof(INK_U) : i == 48 + 6 ? itof(INK_V) : 0);
#endif
#ifdef NBONE
#ifndef REEL
    turn(0, launch);
#endif
    pose(0); u32 at = 0;                               /* (the camera stands still) */
#endif
    P4("toon"); nl();
    screen.start();
    for (;;) {
        screen.idle();
#ifndef NBONE
        turn(frame, launch);
#endif
#ifdef LNQUAD
        screen.run(LLIST);                                              /* the map of depths: its records, then the drawing */
        screen.draw({LPS_AT, LSIZE, MAP, LRECS, LYTAB, LNQUAD, 0x7FFF}); screen.idle();
#endif
        screen.run(LIST);
        screen.flush(); screen.free_to_draw(back != 0);
#ifdef REEL
        if (frame == 1) beside(0);
#endif
        screen.draw({PS_AT, SIZE, back + WY * 512 + WX / 2, RECS, YTAB, NREC, CLEAR, TEX_AT, gpu::log2_size(8, 8)});
#ifdef NBONE
        if (++at == NPOSE) at = 0;
        pose(at);                                                       /* the next frame's, while this one is drawn */
#endif
        screen.idle();
        gpu::leds(frame); screen.present(back);
        if (!(status() & 128)) { screen.flush(); show(back, status() ^ 0x80000000u, SHOWN, NQUAD); screen.start(); }      /* (the PC wants the picture) */
        if (!(frame & 63)) { put4('f'); hex(frame); hex(NQUAD); nl(); }
#ifdef REEL
        if (!frame || (!back && frame >= REEL)) { screen.flush(); reel_end(back, frame); }
#endif
        back ^= FRAME1; frame++;
    }
}
#endif
