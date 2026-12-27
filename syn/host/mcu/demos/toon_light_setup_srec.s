; toon.c with SREC=1: with SHADOW=1: a pair of the coarse model, from the light
; SHC_SEED=1 python3 tools/shc/shc.py shaders/toon.cpp -D SREC=1 -f toon_light_setup -o syn/host/mcu/demos/toon_light_setup_srec.s
    SHL R0, R29, #2
    ADD R10, R0, R31
    SHL R11, R10, #6
    LD R0, [R11 + #131072], @s
    LD R1, [R11 + #131074], @s
    AND R12, R0, #65535
    LD R13, [R12], @p
    AND R14, R1, #65535
    SHR R9, R1, #16
    SHR R2, R13, #16
    LD R8, [R14], @p
    LD R15, [R9], @p
    FCVTS F5, R13
    MOV R7, #131072
    SHR R6, R0, #16
    SHR R0, R15, #16
    LD R16, [R6], @p
    FCVTS F2, R8
    FCVTS F1, R2
    FCVTS F0, R15
    FCVTS F4, R0
    SHR R3, R8, #16
    FSUB F13, F2, F5
    SHR R0, R16, #16
    FSUB F15, F0, F5
    FCVTS F0, R3
    FCVTS F3, R0
    FCVTS F2, R16
    FSUB F2, F2, F5
    FSUB F3, F3, F1
    FSUB F5, F4, F1
    FSUB F4, F0, F1
    FMUL F7, F13, F3
    FMUL F0, F13, F5
    FMUL F1, F2, F4
    FMUL F6, F15, F4
    MOV R1, #-2147450881
    FSUB F1, F1, F7
    FSUB F0, F0, F6
    CMPF.le R4, F1, #0.0
    CMPF.le R5, F0, #0.0
    AND R0, R4, R5
    BNZ R0, L3, L3
    CMOV R16, R4, R13
    MOV R7, #131072
    CMOV R15, R5, R13
    MAX16 R0, R13, R16
    SHR R18, R16, #16
    SHR R17, R15, #16
    MAX16 R19, R8, R15
    MIN16 R5, R8, R15
    MIN16 R4, R3, R17
    MAX16 R1, R2, R18
    MAX16 R0, R0, R19
    MAX16 R17, R3, R17
    MIN16 R2, R2, R18
    MIN16 R3, R13, R16
    MAX16 R1, R1, R17
    MIN16 R5, R3, R5
    MIN16 R18, R2, R4
    ADD R17, R1, #-8
    ADD R2, R0, #-8
    ADD R1, R18, #7
    ADD R0, R5, #7
    AND R1, R1, #65520
    AND R4, R0, #65520
    AND R0, R17, #65520
    AND R3, R2, #65520
    CMP.ltu R3, R3, R4
    CMP.ltu R0, R0, R1
    MOV R1, #-2147450881
    OR R0, R0, R3
    BNZ R0, L3, L3
    FRCP F6, F0
    SHL R2, R2, #10
    LD R4, [R9 + #2], @p
    FRCP F0, F1
    LD R0, [R12 + #2], @p
    AND R7, R18, #64512
    SHR R1, R5, #6
    FCVTS F14, R0
    AND R3, R2, #66060288
    FMUL F1, F5, F6
    LD R5, [R6 + #2], @p
    FMUL F12, F13, F0
    FMUL F10, F4, F0
    FMUL F8, F3, F0
    AND R1, R1, #1008
    LD R2, [R14 + #2], @p
    SHL R6, R17, #16
    ADD R1, R1, R7
    AND R6, R6, #-67108864
    FCVTS F3, R5
    FSUB F11, F3, F14
    FCVTS F5, R4
    FMUL F3, F4, F6
    FCVTS F4, R2
    ST [R11 + #131100], R16, @s
    FSUB F9, F4, F14
    FSUB F5, F5, F14
    FMUL F0, F2, F0
    FMUL F2, F15, F6
    ST [R11 + #131078], R13, @s
    FMUL F7, F2, F9
    FMUL F2, F12, F11
    FMUL F4, F10, F11
    FMUL F6, F13, F6
    ST.F [R11 + #131090], F14, @s
    ADD R1, R1, R6
    FMUL F6, F6, F5
    FMUL F1, F1, F9
    FMUL F8, F8, F9
    FMUL F0, F0, F9
    FSUB F4, F4, F8
    FSUB F6, F6, F7
    MIN16 R0, R0, R5
    ST.F [R11 + #131094], F6, @s
    FMUL F3, F3, F5
    ST.F [R11 + #131074], F4, @s
    MIN16 R2, R2, R4
    FSUB F1, F1, F3
    ST.F [R11 + #131072], F14, @s
    MIN16 R0, R0, R2
    SHL R2, R0, #4
    AND R2, R2, #983040
    ST [R11 + #131098], R15, @s
    FSUB F0, F0, F2
    ST.F [R11 + #131092], F1, @s
    ADD R0, R0, #65534
    ADD R1, R1, R3
    ST.F [R11 + #131076], F0, @s
    ADD R1, R1, R2
    AND R0, R0, #65535
    ST [R11 + #131102], R8, @s
    XOR R1, R1, #524291
    ADD R7, R0, #851968
L3:
    JOIN
    ST [R11 + #131128], R7, @s
    ST [R11 + #131096], R7, @s
    SHL R0, R10, #1
    LDK R2, #16
    ADD R0, R0, R2
    ST [R0], R1, @g
    EXIT
