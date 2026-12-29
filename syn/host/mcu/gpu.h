/* The GPU's commands from the CPU on the chip (band_host_system.sv, MCU = 1). Words only: the memory has no byte writes. */
#ifndef GPU_H
#define GPU_H
typedef unsigned u32;
#ifdef AE350
/* the chip's RISC-V (band_host_system, MCU = 2): the same words on its APB bus. A command may make the GPU read what was stored before it: fence */
#define IO ((volatile u32 *)0xF8000000u)
#define SYNC() __asm__ volatile("fence" ::: "memory")
#else
#define IO ((volatile u32 *)0x80000000u)
#define SYNC() ((void)0)
#endif
static inline void reg(int r, u32 v) { SYNC(); IO[r] = v; }              /* a register of the raster unit */
static inline void ctrl(int r, u32 v) { SYNC(); IO[32 + r] = v; }        /* CTRL r of spi_host.sv */
#define SCAN 1
#define BUSY 2
#define DONE 32
static inline u32 status(void) { return IO[0]; }
static inline void wait_idle(void) { while (status() & (BUSY | 16)); }
static inline void run_list(u32 at) { ctrl(7, at); while (!(status() & DONE)); }        /* launches, one after the other */
static inline void program(u32 at) { ctrl(0, 1); ctrl(6, at); ctrl(0, 0); }
static inline void burst(u32 at, const u32 *w) { SYNC(); IO[128] = at; for (int i = 0; i < 8; i++) IO[64 + i] = w[i]; }     /* 8 words into the SDRAM */
/* The board's SPI flash. A read goes on with flash_next() as long as CS is low */
static inline void flash_cs(u32 v) { IO[129] = v; }            /* (also lets go of the SD card) */
static inline u32 flash_xfer(u32 v) { IO[130] = v; return IO[130]; }
static inline void flash_byte(u32 c) { IO[138] = c << 24; (void)IO[130]; }       /* 8 bits only ("write enable" is taken only so) */
static inline u32 flash_next(void) { return flash_xfer(0); }
static inline void flash_open(u32 byte) { flash_cs(1); flash_cs(0); flash_xfer(0x03000000u | byte); }
/* The six lamps (bit n: LEDn) and the second button (S1 is the reset) */
static inline void set_leds(u32 v) { IO[133] = v; }
#define S2 256
static inline u32 button(void) { return status() & S2; }
#include "sd.h"
#endif
