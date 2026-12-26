/* A motion without a host, from the SDRAM, where load.c put this program and its data (anim.py): the frames for ever, 30 a second: the numbers that change (the bones' matrices, the map of the shadow,
   the face's vertices, a few constants) are copied by the SDRAM's 8-word buffer, the GPU draws into the frame that is not on the screen, the screen changes over in its blanking.
   From ANIM on a record for each frame: {the picture's sum (2 words), the frame's number, 0 ..}, then two lists: 8 addresses with their 8 bursts behind them, and so on;
   an address with bit 31 ends it and is the place of what comes next. The first list has what only the vertices and the setup read (copied while the frame before is still drawn), the
   second what the drawing reads.
     anm  the first round, every picture summed up: frames, wrong ones; then the screen runs at full speed
     bad  a wrong picture: its number, its sum
     .    a round is over
   Lamp 2: the pictures were. Bytes to the board: 0 for 200 ms, FF 8 times, 0, k: the picture of frame k behind "PIC\n"; k = FF: every picture is summed up again for a round */
#include "gpu.h"
#include "uart.h"
#include "frame.h"
#include "serin.h"
#ifdef RVP              /* (rv_pipe.sv: load.c is the main program) */
#define main player
#endif
#if FW > 512            /* (frame.h: the picture's size; the second frame and the words from line to line as in band_host_system.sv) */
#define FRAME1 0x1A0000
#define WIDE 32
#define LINE 512
#else
#define FRAME1 0x10000
#define WIDE 0
#define LINE 256
#endif
#ifdef ONEFRAME         /* (a circuit without the second frame) */
#define BACK 0
#define SHOW(b)
#else
#define BACK FRAME1
#define SHOW(b) IO[134] = (b) >> 16 | WIDE
#endif
#define IDLE() while (status() & (BUSY | 16))
/* the frame's words: their sum, or out they go */
static __attribute__((noinline)) u32 picture(u32 at, u32 *b, int out) {
    u32 s = 0, r = 0;
    for (u32 y = at; y < at + FH * LINE; y += LINE) for (u32 x = y; x < y + FW / 2; x += 8) {
        IO[131] = x; for (int i = 0; i < 8; i++) { u32 w = IO[136 + i]; s += w; r += s; if (out) for (int k = 4; k; k--, w >>= 8) put(w); }
    }
    *b = r; return s;
}
static u32 at;
/* what a list has goes to its place; at: what comes behind the list */
static __attribute__((noinline)) void copy(void) {
    u32 l[8];
    for (;;) {
        IO[131] = at; for (int i = 0; i < 8; i++) l[i] = IO[136 + i];
        at += 8;
        for (int i = 0; i < 8; i++, at += 8) {
            if (l[i] >> 31) { at = l[i] & 0x1FFFFF; return; }
            IO[131] = at; IO[128] = l[i]; IO[71] = IO[143];       /* (the buffer's eighth word starts the write) */
        }
    }
}
static u32 sa, sb, no;
static __attribute__((noinline)) void head(void) { IO[131] = at; sa = IO[136]; sb = IO[137]; no = IO[138]; at += 8; copy(); }
int main(void) {
    u32 back = BACK, sum = FRAMES, wrong = 0, want = -1u;
    at = ANIM; head();
    for (;;) {
        u32 a, b, n, q, f0;
        copy();
        run_list(LIST); program(PROG);
        while (BACK && !(status() & 64) == !back);                /* until the other frame is on the screen (the frame's vertices and its setup are done meanwhile) */
        f0 = status();
        for (const u32 *p = regs; p < regs + sizeof regs / 4; p++) reg(*p >> 24, *p & 0xFFFFFF);
        reg(28, back); IDLE(); reg(1, 4); IDLE();
        reg(1, COUNT); reg(1, 8);
        a = sa; b = sb; n = no; head();                          /* the next frame's vertices and matrices, while this one is drawn */
        IDLE();
#ifndef NOFIELD          /* (a circuit without bit 31) */
        while (BACK && (int)(status() ^ f0) >= 0);               /* (bit 31 changes with every 1/60 s) every frame stays for two, however fast it was drawn */
#endif
        SHOW(back);
        if (!sum && !n) put('.');                                /* a point for every round: the speed can be timed from outside */
        if (sum) {
            u32 p = picture(back, &q, 0); if ((p ^ a) | (q ^ b)) { wrong++; P4("bad "); hex(n); hex(q); nl(); }
            if (!--sum) { P4("anm "); hex(FRAMES); hex(wrong); nl(); IO[133] = wrong ? 1 : 3; wrong = 0;
#ifdef ONCE
                put(4); for (;;) ;
#endif
            }
        }
        if (n == want) { P4("PIC\n"); picture(back, &q, 1); nl(); want = -1u; }
        if (!(status() & 128)) { while (byte() != 255); sync(); want = byte(); if (want == 255) sum = FRAMES; }
        back ^= BACK;
    }
}
