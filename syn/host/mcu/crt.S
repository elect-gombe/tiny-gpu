/* SECOND (mk.sh adds it when MAXB is over 16384): the loader brings only the first FIRST bytes of the program. Before main, what is behind them is read from
   where the program came from: the serial line (bootser.S's loop; the sender just goes on) or, with -DFLASH, the flash that boot.S left reading. Highest byte first,
   in words. rv_pipe.sv's cache holds code and data together, so what is stored here can be run. PRELOADED: it is all in the memory already (an emulator) */
#ifndef FIRST
#define FIRST 0x4000
#endif
    .section .text.start
    .globl _start
_start:
#ifdef RVP
    li sp, 0x7FFF00
#else
    li sp, 1920
#endif
#if defined RVP && defined SECOND && !defined PRELOADED
    li t1, 0x7F0000 + FIRST
    la t2, __image_end
    bgeu t1, t2, 9f
    lui t0, 0x80000
#ifdef FLASH
2:  sw a0, 520(t0)          /* 32 bits out and in (word 130) */
    lw a0, 520(t0)
#else
2:  li t3, 4
3:  lw a1, 0(t0)            /* a byte: the start bit */
    andi a1, a1, 128
    bnez a1, 3b
    li a2, 10
    li a3, 90
    j 5f
4:  lw a3, 0(t0)
    andi a3, a3, 128
    srli a1, a1, 1
    or a1, a1, a3
    li a3, 179
5:  addi a3, a3, -1
    bnez a3, 5b
    addi a2, a2, -1
    bnez a2, 4b
    slli a0, a0, 8
    or a0, a0, a1
    addi t3, t3, -1
    bnez t3, 3b
#endif
    sw a0, 0(t1)
    addi t1, t1, 4
    bltu t1, t2, 2b
9:
#endif
    call main
1:  j 1b
