/* The SD card, in SPI mode, read only (included by gpu.h). sd_init() once, then sd_read(block, 128 words). It shares the flash's shift register: between these calls
   the flash may be used (flash_cs lets go of the card), not within one. Errors are returned, nothing waits for ever.
     if (sd_init() == 0 && sd_read(0, w) == 0) ...            // block 0: w[127] >> 16 is 0xAA55 on a formatted card */
#ifndef SD_H
#define SD_H
#define SD_CS1 1u               /* IO[129]: the flash not selected */
#define SD_SEL 2u               /* the card selected */
#define SD_CK 4u
#define SD_MAN 8u               /* MOSI is SD_BIT */
#define SD_BIT 16u
#define SD_MISO 512u            /* status() */

static u32 sd_blocks_are_bytes;         /* a card up to 2 GB: its addresses are bytes */

static inline void sd_wait(void) { for (u32 i = 0; i < 40; i++) __asm__ volatile(""); }          /* half a bit: under 400 kHz */
/* a byte bit by bit, at the start */
static __attribute__((noinline, unused)) u32 sd_slow(u32 sel, u32 v) {
    u32 r = 0;
    for (int i = 7; i >= 0; i--) {
        u32 o = SD_CS1 | sel | SD_MAN | ((v >> i & 1) ? SD_BIT : 0);
        IO[129] = o; sd_wait(); IO[129] = o | SD_CK; sd_wait();
        r = r << 1 | ((status() & SD_MISO) != 0);
        IO[129] = o;
    }
    return r;
}
static inline void sd_slow_end(void) { sd_slow(0, 255); IO[129] = SD_CS1; }        /* (8 clocks more: the card lets go of MISO) */
/* a command, slowly; its answer R1 (255: none). The card stays selected (for what follows R1) */
static __attribute__((noinline, unused)) u32 sd_slow_cmd(u32 c, u32 arg, u32 crc) {
    sd_slow_end(); sd_slow(SD_SEL, 255); sd_slow(SD_SEL, 0x40 | c);
    for (int i = 24; i >= 0; i -= 8) sd_slow(SD_SEL, arg >> i);
    sd_slow(SD_SEL, crc);
    u32 r = 255;
    for (int i = 0; i < 10 && (r & 128); i++) r = sd_slow(SD_SEL, 255);
    return r;
}
/* 0, or what failed: 1 no card (CMD0), 2 the voltage check, 3 it does not get ready, 4 CMD58 / CMD16 */
static __attribute__((noinline, unused)) int sd_init(void) {
    /* a card that was left in the middle of a read (the board was reset, the circuit loaded again) goes on sending: let it finish */
    for (int i = 0; i < 600; i++) sd_slow(SD_SEL, 255);
    sd_slow_end();
    for (int i = 0; i < 10; i++) sd_slow(0, 255);                       /* 74 clocks and more, not selected */
    u32 r = 255, v2, t;
    for (t = 0; t < 10 && r != 1; t++) r = sd_slow_cmd(0, 0, 0x95);
    if (r != 1) return sd_slow_end(), 1;
    r = sd_slow_cmd(8, 0x1AA, 0x87);
    v2 = !(r & 4);
    if (v2) { u32 e = 0; for (int i = 0; i < 4; i++) e = e << 8 | sd_slow(SD_SEL, 255); if ((e & 0xFFF) != 0x1AA) return sd_slow_end(), 2; }
    for (t = 0; t < 2000; t++) {                                        /* ACMD41, a second and more */
        sd_slow_cmd(55, 0, 1);
        if (!(r = sd_slow_cmd(41, v2 ? 0x40000000u : 0, 1))) break;
    }
    if (r) return sd_slow_end(), 3;
    u32 ocr = 0;
    if (v2) { if (sd_slow_cmd(58, 0, 1)) return sd_slow_end(), 4; for (int i = 0; i < 4; i++) ocr = ocr << 8 | sd_slow(SD_SEL, 255); }
    sd_blocks_are_bytes = !(ocr & 0x40000000u);
    if (sd_blocks_are_bytes && sd_slow_cmd(16, 512, 1)) return sd_slow_end(), 4;
    sd_slow_end();
    return 0;
}

/* fast: 32 bits at a time through the flash's shift register, taken apart into bytes */
static u32 sd_buf, sd_left;
static inline u32 sd_byte(void) {
    if (!sd_left) { sd_buf = flash_xfer(0xFFFFFFFFu); sd_left = 4; }
    u32 b = sd_buf >> 24; sd_buf <<= 8; sd_left--;
    return b;
}
/* block n (512 bytes) into w, the first byte in w[0]'s low bits. 0, or: 1 the command refused, 2 no data came */
static __attribute__((noinline, unused)) int sd_read(u32 n, u32 *w) {
    u32 arg = sd_blocks_are_bytes ? n << 9 : n, r = 255, i;
    IO[129] = SD_CS1 | SD_SEL;
    flash_xfer(0xFFFF5100u | arg >> 24); flash_xfer(arg << 8 | 0x01);          /* FF FF, CMD17, its address, a CRC nobody looks at */
    sd_left = 0;
    for (i = 0; i < 16 && (r & 128); i++) r = sd_byte();
    int e = r ? 1 : 0;
    if (!e) {
        for (i = 0, r = 255; i < 400000 && r == 255; i++) r = sd_byte();       /* the token, after 100 ms at most */
        if (r != 0xFE) e = 2;
    }
    if (!e) {
        for (i = 0; i < 128; i++) { u32 v = sd_byte(); v |= sd_byte() << 8; v |= sd_byte() << 16; w[i] = v | sd_byte() << 24; }
        sd_byte(); sd_byte();                                                  /* CRC */
    }
    IO[129] = SD_CS1; flash_xfer(0xFFFFFFFFu);
    return e;
}
#endif
