    .section .text.start
    .globl _start
_start:
    li sp, 1920
    call main
1:  j 1b
