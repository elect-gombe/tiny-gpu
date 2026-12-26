/* A motion without a host, from the SDRAM, where load.c put this program and its data (anim.py): the frames for ever, 30 a second: the numbers that change (the bones' matrices, the map of the shadow,
   the face's vertices, a few constants) are copied by the SDRAM's 8-word buffer, the GPU draws into the frame that is not on the screen, the screen changes over in its blanking.
   From ANIM on a record for each frame: {the picture's sum (2 words), the frame's number, 0 ..}, then lists of 8 addresses with their 8 bursts behind them; an address with bit 31 ends it: the next record.
     anm  the first round, every picture summed up: frames, wrong ones; then the screen runs at full speed
     bad  a wrong picture: its number, its sum
     .    a round is over
   Lamp 2: the pictures were. Bytes to the board: 0 for 200 ms, FF 8 times, 0, k: the picture of frame k behind "PIC\n"; k = FF: every picture is summed up again for a round */
#include "gpu.h"
#include "uart.h"
#include "frame.h"
#include "serin.h"
#ifdef ONEFRAME         /* (a circuit without the second frame) */
#define BACK 0
#define SHOW(b)
#else
#define BACK 0x10000
#define SHOW(b) IO[134] = (b) >> 16
#endif
#define IDLE() while (status() & (BUSY | 16))
/* the frame's words: their sum, or out they go */
static __attribute__((noinline)) u32 picture(u32 at, u32 *b, int out) {
    u32 s = 0, r = 0;
    for (u32 y = at; y < at + 240 * 256; y += 256) for (u32 x = y; x < y + 160; x += 8) {
        IO[131] = x; for (int i = 0; i < 8; i++) { u32 w = IO[136 + i]; s += w; r += s; if (out) for (int k = 4; k; k--, w >>= 8) put(w); }
    }
    *b = r; return s;
}
int main(void) {
    u32 at = ANIM, back = BACK, sum = FRAMES, wrong = 0, want = -1u;
    for (;;) {
        u32 l[8], sa, sb, no, f;
        IO[131] = at; sa = IO[136]; sb = IO[137]; no = IO[138];
        for (at += 8;;) {
            IO[131] = at; for (int i = 0; i < 8; i++) l[i] = IO[136 + i];
            at += 8; int i;
            for (i = 0; i < 8 && !(l[i] >> 31); i++, at += 8) { IO[131] = at; IO[128] = l[i]; IO[71] = IO[143]; }      /* (the buffer's eighth word starts the write) */
            if (i < 8) { at = l[i] & 0x1FFFFF; break; }
        }
        run_list(LIST); program(PROG);
        for (const u32 *p = regs; p < regs + sizeof regs / 4; p++) reg(*p >> 24, *p & 0xFFFFFF);
        reg(28, back); IDLE(); reg(1, 4); IDLE();
        reg(1, COUNT); reg(1, 8); IDLE();
        SHOW(back);
        while (BACK && !(status() & 64) == !!back);                       /* until it is on the screen: the next one, ready after one field and before two, then takes two of 1/60 s */
        if (!sum && !no) put('.');                               /* a point for every round: the speed can be timed from outside */
        if (sum) {
            u32 q, p = picture(back, &q, 0); if ((p ^ sa) | (q ^ sb)) { wrong++; P4("bad "); hex(no); hex(q); nl(); }
            if (!--sum) { P4("anm "); hex(FRAMES); hex(wrong); nl(); IO[133] = 1 | (!wrong) << 1; wrong = 0;
#ifdef ONCE
                put(4); return 0;
#endif
            }
        }
        if (no == want) { P4("PIC\n"); picture(back, &f, 1); nl(); want = -1u; }
        if (!(status() & 128)) { while (byte() != 255); sync(); want = byte(); if (want == 255) sum = FRAMES; }
        back ^= BACK;
    }
}
