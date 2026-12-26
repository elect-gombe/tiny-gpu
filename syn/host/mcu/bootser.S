# A loader for the serial line instead of the flash (the same 32 words as boot.S): waits for the bytes 00 00 02 53, then takes 448 words, highest byte first, to byte 128 on and jumps there.
# A bit is 38 + 11 * D cycles: D = 46 is 115200 baud at 63 MHz. Each byte: nine samples from the middle of the start bit on, which falls out at the end; it returns in the middle of the stop bit.
#ifdef RVP               /* rv_pipe.sv: a bit is 10 + 3 * D cycles; 4096 bytes (END_PAGE) to 0x7F0000, in words, highest byte first too: the chip loses bits in byte stores */
#define TO lui  t1, 0x7F0
#ifndef END              /* 0x7F1: 4096 bytes; a longer program: RVP=1 mk.sh bootser.S X.hex -DEND_PAGE=0x7F2 (8192) */
#ifndef END_PAGE
#define END_PAGE 0x7F1
#endif
#define END lui  s3, END_PAGE
#endif
#ifndef D
#define D 179
#define DH 90
#endif
#else
#define TO li   t1, 128
#define END li   s3, 1920
#endif
#ifndef D
#define D 46
#define DH 22
#endif
    .section .text.start
    .globl _start
_start:
    lui  s0, 0x80000
    li   s2, 0x253
1:  jal  byte
    bne  a0, s2, 1b
    TO
    END
2:  li   s4, 4
3:  jal  byte
    addi s4, s4, -1
    bnez s4, 3b
    sw   a0, 0(t1)
    addi t1, t1, 4
    bne  t1, s3, 2b
#ifdef RVP               /* (runs at 0x7FFF80: 0x7F0000 is 0xFF80 below, one instruction) */
    j    _start - 0xFF80
#else
    jr   128(zero)
#endif
byte:
    lw   a1, 0(s0)
    andi a1, a1, 128
    bnez a1, byte
    li   a2, 10
    li   a3, DH
    j    5f
4:  lw   a3, 0(s0)
    andi a3, a3, 128
    srli a1, a1, 1
    or   a1, a1, a3
    li   a3, D
5:  addi a3, a3, -1
    bnez a3, 5b
    addi a2, a2, -1
    bnez a2, 4b
    slli a0, a0, 8
    or   a0, a0, a1
    ret
