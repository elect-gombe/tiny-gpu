; syn/host/mcu/examples/gputest.c: random operands through the instructions, checked by the CPU
; thread i: a, b = region 0 words 2i, 2i+1; 24 results to region 1 words 24i ..; one more word anywhere in the SDRAM
    MUL R1, R29, #4
    ADD R1, R1, R31
    SHL R2, R1, #2              ; halves: 4 i
    LD R3, [R2], @g             ; a
    LD R4, [R2 + #2], @g        ; b
    MUL R5, R1, #48             ; 24 words a thread
    ADD R5, R5, #65536          ; region 1
    ADD R6, R3, R4
    ST [R5], R6, @s
    SUB R6, R3, R4
    ST [R5 + #2], R6, @s
    AND R6, R3, R4
    ST [R5 + #4], R6, @s
    OR R6, R3, R4
    ST [R5 + #6], R6, @s
    XOR R6, R3, R4
    ST [R5 + #8], R6, @s
    SHL R6, R3, R4
    ST [R5 + #10], R6, @s
    SHR R6, R3, R4
    ST [R5 + #12], R6, @s
    MUL R6, R3, R4
    ST [R5 + #14], R6, @s
    MULHU R6, R3, R4
    ST [R5 + #16], R6, @s
    CMP.eq R6, R3, R4
    ST [R5 + #18], R6, @s
    CMP.lt R6, R3, R4
    ST [R5 + #20], R6, @s
    CMP.ltu R6, R3, R4
    ST [R5 + #22], R6, @s
    MOV R6, R3
    CMOV R6, R4, #77
    ST [R5 + #24], R6, @s
    BNZ R3, T1, J1              ; threads that go different ways
    ADD R7, R4, #2
    BR J1
T1:
    ADD R7, R3, #1
J1:
    JOIN
    ST [R5 + #26], R7, @s
    AND R9, R3, #7              ; a loop, another number of turns in each thread
    MOV R8, #0
L:
    CMP.eq R10, R9, #0
    BNZ R10, E, E
    ADD R8, R8, R4
    SUB R9, R9, #1
    BR L
E:
    JOIN
    ST [R5 + #28], R8, @s
    LDK R6, #16
    ADD R6, R6, R1
    ST [R5 + #30], R6, @s
    AND R11, R3, #127           ; floating point, on small integers: exact
    AND R12, R4, #127
    FCVTU F1, R11
    FCVTU F2, R12
    FADD F3, F1, F2
    FCVTI R6, F3
    ST [R5 + #32], R6, @s
    FSUB F3, F1, F2
    FCVTI R6, F3
    ST [R5 + #34], R6, @s
    FMUL F3, F1, F2
    FCVTI R6, F3
    ST [R5 + #36], R6, @s
    ST [R5 + #38], F3, @s       ; the number's bits
    CMPF.lt R6, F1, F2
    ST [R5 + #40], R6, @s
    ADD R11, R11, #1
    FCVTU F1, R11
    FRCP F4, F1
    FMUL F4, F4, F1
    ST [R5 + #42], F4, @s       ; 1 / x * x
    MIN16 R6, R3, R4
    ST [R5 + #44], R6, @s
    MAX16 R6, R3, R4
    ST [R5 + #46], R6, @s
    LDK R6, #17                 ; bit 22: anywhere in the SDRAM
    ADD R6, R6, R1
    ADD R6, R6, R1
    ST [R6], R3, @p
    EXIT
