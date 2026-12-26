# The loader: the last 32 words of rv_min's memory, where it starts with MCU = 2. The board's SPI flash from byte 0x100000 on (behind the bitstream):
# a mark, the program's length in words, the program (to byte 128 on, then it runs). The flash is left reading: what follows is the program's.
# Without the mark it stops and leaves the GPU to the host's SPI.
#ifdef RVP               /* rv_pipe.sv: the program goes into the SDRAM */
#define TO lui  t1, 0x7F0
#define GO lui  t0, 0x7F0
#else
#define TO li   t1, 128
#define GO li   t0, 128
#endif
    .section .text.start
    .globl _start
_start:
    li   s0, 0x80000200         # word 128 of the outside; + 4: CS, + 8: 32 bits out and in
    li   s1, 1
    sw   s1, 4(s0)
    sw   zero, 4(s0)
    li   a0, 0x03100000         # read from 0x100000
    jal  xfer
    jal  xfer
    li   t0, 0x52563230         # "RV20"
    bne  a0, t0, stop
    jal  xfer
    mv   t0, a0
    TO
1:  jal  xfer
    sw   a0, 0(t1)
    addi t1, t1, 4
    addi t0, t0, -1
    bnez t0, 1b
    GO
    jr   t0
xfer:
    sw   a0, 8(s0)
    lw   a0, 8(s0)
    ret
stop:
    sw   s1, 4(s0)
2:  j    2b
