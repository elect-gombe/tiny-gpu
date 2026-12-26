    .section .text.start
    .globl _start
_start:
#ifdef RVP
    li sp, 0x7FFF00
#else
    li sp, 1920
#endif
    call main
1:  j 1b
