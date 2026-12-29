/* The chip's RISC-V (band_host_system, MCU = 2): the program at 0x80000000 in a block RAM, the stack at the top of the GPU's 8 MB */
    .section .text.start
    .globl _start
_start:
    csrci 0x7ca, 3          /* mcache_ctl: no I or D cache, so the GPU sees what is stored */
    li sp, 0x7F0000
    la t0, __bss_start
    la t1, __bss_end
1:  bgeu t0, t1, 2f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 1b
2:  call main
3:  j 3b
