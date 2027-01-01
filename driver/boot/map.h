/* where things are: the board, or QEMU's "virt" (-bios fw.bin -kernel Image) */
#ifdef BOARD
#define UART 0xF0300020u
#define USHIFT 2
#define UTYPE volatile u32
#ifndef BUS_HZ			/* the circuit's own clock: the buses, mtime, the UART and the SD card hang on it. -DBUS_HZ=66666667 for the faster circuit */
#define BUS_HZ 50000000u
#endif
#ifndef DIVISOR
#if BUS_HZ == 50000000		/* / 10 / 5 = 1 Mbaud */
#define OVERSAMPLE 10
#define DIVISOR 5
#elif BUS_HZ == 66666667	/* / 22 / 3 = 1.0101 Mbaud (the oversampling must be even) */
#define OVERSAMPLE 22
#define DIVISOR 3
#define SD_CLOCK 2u		/* / 2 = 33.3 MHz; Linux reads a card at this speed on circuit f10 without an error */
#elif BUS_HZ == 70000000	/* / 14 / 5 = 1 Mbaud */
#define OVERSAMPLE 14
#define DIVISOR 5
#define SD_CLOCK 2u		/* / 2 = 35 MHz */
#elif BUS_HZ == 80000000	/* / 16 / 5 = 1 Mbaud */
#define OVERSAMPLE 16
#define DIVISOR 5
#define SD_CLOCK 2u		/* / 2 = 40 MHz */
#elif BUS_HZ == 75000000	/* / 14 / 5 = 1.0714 Mbaud: the PC has to follow */
#define OVERSAMPLE 14
#define DIVISOR 5
#define SD_CLOCK 2u		/* / 2 = 37.5 MHz */
#elif BUS_HZ == 70833333	/* 850 / 12; / 14 / 5 = 1.0119 Mbaud */
#define OVERSAMPLE 14
#define DIVISOR 5
#define SD_CLOCK 2u		/* / 2 = 35.4 MHz */
#else
#error "OVERSAMPLE and DIVISOR for this clock"
#endif
#endif
#define MTIME 0xE6000000u
#define MARKS 0xF800061Cu		/* what this circuit has: bit 17: SDHOST. To be asked first: older circuits have the GPU's registers at SDHOST */
#define SDHOST 0xF8050000u
#define MTIMECMP 0xE6000008u
#define KERNEL 0x10400000u		/* (the GPU has the first 256 MB) */
#else
#define UART 0x10000000u
#define USHIFT 0
#define UTYPE volatile u8
#define MTIME 0x200BFF8u
#define MTIMECMP 0x2004000u
#define KERNEL 0x80400000u
#define BUS_HZ 50000000u		/* (only for the watch) */
#define QEMU_OFF 0x100000u
#endif
