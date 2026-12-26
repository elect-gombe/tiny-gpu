; thread i writes i * i + k to the 32-bit word i of region 0; k: constant 16 of the launch
    MUL R1, R29, #4             ; R29: the block's number; a block is one warp of 4 threads
    ADD R1, R1, R31             ; R31: the thread's number in the block -> i
    MUL R2, R1, R1
    LDK R4, #16
    ADD R2, R2, R4
    ADD R3, R1, R1              ; an address counts 16-bit halves: 2 i
    ST [R3], R2, @g             ; the region is bits 17:16 of the address (0 here); @g: a mark for sim/sched32.py
    EXIT
