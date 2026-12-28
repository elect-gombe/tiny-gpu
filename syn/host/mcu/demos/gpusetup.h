/* The demos whose triangles the GPU makes: compute shaders write the records, knot_ps.s draws them. A demo gives, before it includes this: NAME4, CLEAR, NPROG,
   NLAUNCH, NPAIR; and after it: texel(x, y), programs[NPROG] (their words and how many), jobs[NLAUNCH] (which program, how many threads), setup(),
   prepare(frame, c) (writes the frame's data and the launches' constants 16 .. 31), cpu_pairs(frame) (the pairs the CPU makes itself, from pair 0 on); at its end
   it includes gpumain.h */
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
typedef struct { u32 prog, threads; } Job;              /* one launch */
