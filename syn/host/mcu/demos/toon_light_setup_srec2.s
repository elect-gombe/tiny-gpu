; toon.c with SREC=2: with SHADOW=1: a pair of the coarse model, from the light
; SHC_SEED=1 python3 tools/shc/shc.py shaders/toon.cpp -D SREC=2 -f toon_light_setup -o syn/host/mcu/demos/toon_light_setup_srec2.s
    SHL R0, R29, #2
    ADD R9, R0, R31
    SHL R10, R9, #6
    LD R0, [R10 + #131072], @s
    LD R1, [R10 + #131074], @s
    AND R11, R0, #65535
    LD R12, [R11], @p
    AND R13, R1, #65535
    SHR R8, R1, #16
    SHR R18, R12, #16
    LD R7, [R13], @p
    LD R14, [R8], @p
    FCVTS F7, R12
    MOV R1, #131072
    SHR R6, R0, #16
    SHR R0, R14, #16
    LD R15, [R6], @p
    FCVTS F2, R7
    FCVTS F1, R18
    FCVTS F0, R14
    FCVTS F6, R0
    SHR R3, R7, #16
    FSUB F3, F2, F7
    SHR R0, R15, #16
    FSUB F4, F0, F7
    FCVTS F0, R3
    FCVTS F5, R0
    FCVTS F2, R15
    FSUB F2, F2, F7
    FSUB F5, F5, F1
    FSUB F7, F6, F1
    FSUB F6, F0, F1
    FMUL F9, F3, F5
    FMUL F0, F3, F7
    FMUL F1, F2, F6
    FMUL F8, F4, F6
    MOV R2, #-2147450881
    FSUB F1, F1, F9
    FSUB F0, F0, F8
    CMPF.le R4, F1, #0.0
    CMPF.le R5, F0, #0.0
    AND R0, R4, R5
    BNZ R0, L3, L3
    CMOV R14, R5, R12
    CMOV R15, R4, R12
    MAX16 R17, R7, R14
    MAX16 R2, R12, R15
    SHR R1, R14, #16
    SHR R0, R15, #16
    MAX16 R5, R18, R0
    MAX16 R16, R3, R1
    MIN16 R4, R12, R15
    MAX16 R16, R5, R16
    MIN16 R5, R7, R14
    ADD R16, R16, #-8
    MAX16 R2, R2, R17
    MIN16 R1, R3, R1
    MIN16 R0, R18, R0
    MIN16 R17, R0, R1
    AND R0, R16, #65520
    ADD R1, R17, #7
    MIN16 R3, R4, R5
    ADD R5, R2, #-8
    ADD R4, R3, #7
    AND R1, R1, #65520
    AND R2, R5, #65520
    AND R4, R4, #65520
    CMP.ltu R0, R0, R1
    MOV R1, #131072
    CMP.ltu R4, R2, R4
    MOV R2, #-2147450881
    OR R0, R0, R4
    BNZ R0, L3, L3
    FRCP F13, F1
    LD R13, [R13 + #2], @p
    SHR R0, R3, #6
    AND R2, R17, #64512
    FRCP F1, F0
    SHL R1, R16, #16
    LD R4, [R8 + #2], @p
    AND R0, R0, #1008
    FMUL F0, F3, F1
    FMUL F12, F5, F13
    FMUL F11, F6, F13
    LD R3, [R11 + #2], @p
    FMUL F5, F6, F1
    FMUL F8, F2, F13
    SHL R8, R5, #10
    LD R5, [R6 + #2], @p
    FCVTS F2, R4
    FCVTS F10, R3
    FSUB F9, F2, F10
    FCVTS F6, R5
    AND R6, R8, #66060288
    MIN16 R4, R13, R4
    FMUL F3, F3, F13
    FMUL F0, F0, F9
    FMUL F2, F4, F1
    FSUB F6, F6, F10
    FCVTS F4, R13
    FMUL F11, F11, F6
    FMUL F1, F7, F1
    ST [R10 + #131102], R7, @s
    FSUB F4, F4, F10
    FMUL F7, F12, F4
    MIN16 R3, R3, R5
    ST [R10 + #131098], R14, @s
    FSUB F7, F11, F7
    ST.F [R10 + #131088], F10, @s
    FMUL F5, F5, F9
    FMUL F1, F1, F4
    FMUL F6, F3, F6
    FMUL F3, F8, F4
    ADD R0, R0, R2
    AND R5, F7, #-65536
    FSUB F3, F3, F6
    FSUB F1, F1, F5
    FMUL F2, F2, F4
    ST [R10 + #131094], R12, @s
    AND R2, R1, #-67108864
    SHR R7, F3, #16
    FSUB F0, F0, F2
    AND R1, F1, #-65536
    MIN16 R4, R3, R4
    SHR R3, F0, #16
    ADD R2, R0, R2
    ADD R0, R4, #65534
    ST [R10 + #131100], R15, @s
    ADD R5, R5, R7
    SHL R4, R4, #4
    AND R0, R0, #65535
    ADD R2, R2, R6
    AND R4, R4, #983040
    ST [R10 + #131090], R5, @s
    ADD R2, R2, R4
    ADD R1, R1, R3
    XOR R2, R2, #524291
    ST [R10 + #131092], R1, @s
    ADD R1, R0, #851968
L3:
    JOIN
    ST [R10 + #131128], R1, @s
    ST [R10 + #131096], R1, @s
    LDK R1, #16
    SHL R0, R9, #1
    ADD R0, R0, R1
    ST [R0], R2, @g
    EXIT
