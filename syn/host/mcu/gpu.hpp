// The GPU as a C++ program on the chip's CPU sees it: programs into the SDRAM, launch lists, drawing, the screen. Header only, everything inline; no constructors and no
// standard library (crt.S calls none). The registers themselves: gpu.h. With -DHOST (the PC's model, demo.py) only what writes the SDRAM is there; burst() is declared before.
//
//   gpu::upload(AT, program);                                  // an array of a .s file (gpuasm.py's header)
//   gpu::List list{AT};  list.put(i, {threads, 0, {a, b, c, d}, PROGRAM}, last);  list.constants(i, 0, k);
//   gpu::Screen screen;  screen.start();
//   screen.run(AT);                                            // the list's launches, to the end
//   screen.draw({PIXEL_PROGRAM, size, target, records, ytab, count, clear});  screen.idle();
//   screen.present(back);                                      // shown at the next free change, 30 a second at the most
// Without a Screen: gpu::run(AT), gpu::draw({..}), wait_idle(), gpu::show_frame(back).
#ifndef GPU_HPP
#define GPU_HPP
#ifndef HOST
#include "gpu.h"
#endif

namespace gpu {

// ---- the SDRAM
/* a program: whole bursts of 8 words, zeros behind its end */
inline void upload(u32 at, const u32 *p, u32 n) {
    for (u32 i = 0; i < n; i += 8) { u32 w[8]; for (u32 j = 0; j < 8; j++) w[j] = i + j < n ? p[i + j] : 0; burst(at + i, w); }
}
template <unsigned N> inline void upload(u32 at, const u32 (&p)[N]) { upload(at, p, N); }
/* a word address as a shader takes it (tgpu.h: sdram()) */
constexpr u32 far(u32 word) { return 0x400000u | word * 2; }

// ---- launches
/* one launch of a list (docs/gpu-guide.md 4): threads; the DMA's count with its flags (dma()); where the data regions 0 .. 3 start; the program */
struct Launch { u32 threads, load, region[4], program; };
/* the DMA fills `slots` slots of the shared memory; half: each with 8 words, not 16 (SREC = 2) */
constexpr u32 dma(u32 slots, bool half = false) { return slots | (half ? 1u << 14 : 0); }
/* a list in the SDRAM: 24 words a launch, the last 16 of them the launch's constants C[16 ..] */
struct List {
    u32 at;
    inline void put(u32 i, const Launch &l, bool last) const {
        u32 w[8] = {last ? 3u : 2u, l.threads | l.load << 16, l.region[0], l.region[1], l.region[2], l.region[3], l.program, 0};
        burst(at + 24 * i, w);
    }
    /* half 0: C[16 .. 23], 1: C[24 .. 31] */
    inline void constants(u32 i, u32 half, const u32 (&k)[8]) const { burst(at + 24 * i + 8 + 8 * half, k); }
    /* all 16 */
    inline void constants(u32 i, const u32 (&k)[16]) const { burst(at + 24 * i + 8, k); burst(at + 24 * i + 16, k + 8); }
};

// ---- drawing: the raster unit's registers
enum RasterReg { MODE = 0, COMMAND = 1, SIZE = 2, TABLE = 12, CLEAR_COLOUR = 23, ENTRY = 24, TEXTURE = 26, TEXTURE_SIZE = 27, TARGET = 28, RECORDS = 29, YTABLE = 31 };
enum Mode { COMPUTE = 0, RASTER = 5 };
/* the SIZE register: tiles of 64 x 64 across and down, rows of the last tile; rows of the frame 1024 pixels wide */
constexpr u32 area(u32 cols, u32 rows, u32 lines) { return 1u << 17 | 1u << 16 | ((lines - 1) & 63) << 8 | (rows - 1) << 4 | (cols - 1); }
/* 2^w x 2^h texels */
constexpr u32 log2_size(u32 w, u32 h) { return w | h << 4; }

struct Draw {
    u32 program, size, target, records, ytab, count, clear;
    u32 texture = 0, texture_size = 0;                  // texture_size 0: none, its registers (and ENTRY) are not written
};

#ifndef HOST
inline void leds(u32 v) { set_leds(v); }          // bit n: LEDn (0 .. 5)
inline bool s2() { return button() != 0; }          // the second button
inline void flash_end() { flash_cs(1); }

// ---- running: what waits for what is the caller's
inline void mode(Mode m) { reg(MODE, m); }
inline void start(u32 list) { ctrl(7, list); }             // a list's launches
inline void wait_done() { while (!(status() & DONE)); }     // ... to their end
inline void run(u32 list) { start(list); wait_done(); }     // (in compute mode)
/* a draw, started; idle() waits for the raster unit */
template <class Idle> inline void draw(const Draw &d, Idle idle) {
    ::program(d.program); reg(MODE, RASTER); reg(SIZE, d.size);
    if (d.texture_size) { reg(TEXTURE, d.texture); reg(TEXTURE_SIZE, d.texture_size); reg(ENTRY, 0); }
    reg(CLEAR_COLOUR, d.clear); reg(TARGET, d.target); reg(RECORDS, d.records); reg(YTABLE, d.ytab);
    reg(COMMAND, 4); idle(); reg(COMMAND, d.count << 16 | 0x10); reg(COMMAND, 8);
}
inline void draw(const Draw &d) { draw(d, [] { wait_idle(); }); }
/* the frame at `frame` is shown from the screen's next field on (640 wide) */
inline void show_frame(u32 frame) { IO[134] = frame >> 16 | 32; }
/* until the frame at 0 (second = false) or the other one is not on the screen any more */
inline void free_to_draw(bool second) { while (!(status() & 64) == !second); }

/* ---- the screen and the waits for the GPU. It changes over every two of its periods (30 frames/s) at the most; while a finished picture waits for that, the CPU goes on:
   every wait here looks after it. NOWAIT: at once, whatever is on the screen (to measure) */
struct Screen {
    u32 field, fields, waits, ready;                    // bit 31 as last seen; periods since the last change; is a picture waiting; which
    inline void start() { field = status(); fields = 0; }
    u32 look() {
        u32 v = status();
        if ((int)(v ^ field) < 0) { field = v; fields++; }
#ifdef NOWAIT
        fields = 2;
#endif
        if (waits && fields >= 2) { show_frame(ready); waits = 0; fields = 0; }
        return v;
    }
    void idle() { while (look() & (BUSY | 16)); }
    void run(u32 list) { reg(MODE, COMPUTE); ctrl(7, list); while (!(look() & DONE)); }
    inline void draw(const Draw &d) { gpu::draw(d, [this] { idle(); }); }       // starts it: idle() waits
    inline void flush() { while (waits) look(); }       // the waiting picture is on the screen
    /* until the frame at 0 (second = false) or the other one is not on the screen any more */
    inline void free_to_draw(bool second) {
#ifndef NOWAIT
        while (!(look() & 64) == !second);
#else
        (void)second;
#endif
    }
    inline void present(u32 frame) { ready = frame; waits = 1; look(); }
};
#endif

}
#endif
