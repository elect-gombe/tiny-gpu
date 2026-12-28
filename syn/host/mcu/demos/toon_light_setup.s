; toon.cpp: with SHADOW=1: a pair of the coarse model, from the light
; SHC_SEED=2 python3 tools/shc/shc.py shaders/toon.cpp -f toon_light_setup -o syn/host/mcu/demos/toon_light_setup.s
    SHL R0, R29, #2
    ADD R10, R0, R31
    SHL R11, R10, #6
    LD R0, [R11 + #131074], @s
    LD R1, [R11 + #131072], @s
    MOV R9, #131072
    SHR R12, R1, #16
    AND R13, R0, #65535
    AND R7, R1, #65535
    LD R14, [R12], @p
    MOV R5, #-2147450881
    LD R8, [R13], @p
    SHR R6, R0, #16
    SHR R4, R8, #16
    LD R15, [R6], @p
    SHR R0, R14, #16
    FCVTS F5, R0
    FCVTS F1, R15
    LD R16, [R7], @p
    FCVTS F6, R4
    FCVTS F3, R8
    SHR R2, R16, #16
    SHR R0, R15, #16
    FCVTS F8, R2
    FCVTS F2, R16
    FCVTS F4, R0
    FCVTS F0, R14
    FSUB F5, F5, F8
    FSUB F3, F3, F2
    FSUB F11, F4, F8
    FSUB F4, F1, F2
    FMUL F7, F3, F5
    FMUL F1, F3, F11
    FSUB F6, F6, F8
    FSUB F2, F0, F2
    FMUL F8, F4, F6
    FMUL F0, F2, F6
    FSUB F1, F1, F8
    FSUB F0, F0, F7
    CMPF.le R3, F1, #0.0
    CMPF.le R1, F0, #0.0
    AND R0, R1, R3
    BNZ R0, L3, L3
    CMOV R14, R1, R16
    CMOV R15, R3, R16
    MOV R9, #131072
    MIN16 R1, R16, R14
    SHR R17, R14, #16
    SHR R3, R15, #16
    MAX16 R0, R2, R17
    MAX16 R5, R16, R14
    MAX16 R18, R4, R3
    MIN16 R3, R4, R3
    MAX16 R0, R0, R18
    MIN16 R2, R2, R17
    ADD R17, R0, #-8
    AND R0, R17, #65520
    MAX16 R4, R8, R15
    MAX16 R4, R5, R4
    MIN16 R2, R2, R3
    MIN16 R3, R8, R15
    ADD R18, R4, #-8
    MIN16 R1, R1, R3
    ADD R4, R2, #7
    ADD R5, R1, #7
    AND R3, R18, #65520
    AND R5, R5, #65520
    AND R4, R4, #65520
    CMP.ltu R3, R3, R5
    CMP.ltu R0, R0, R4
    MOV R5, #-2147450881
    OR R0, R0, R3
    BNZ R0, L3, L3
    FRCP F13, F0
    SHR R0, R1, #6
    AND R3, R2, #64512
    LD R2, [R12 + #2], @p
    FMUL F8, F5, F13
    FMUL F7, F3, F13
    LD R4, [R6 + #2], @p
    SHL R1, R17, #16
    FRCP F0, F1
    AND R6, R1, #-67108864
    LD R5, [R7 + #2], @p
    FMUL F1, F2, F13
    SHL R1, R18, #10
    AND R0, R0, #1008
    AND R1, R1, #66060288
    FCVTS F12, R2
    ADD R0, R0, R3
    FMUL F2, F3, F0
    FMUL F4, F4, F0
    ST [R11 + #131102], R8, @s
    LD R3, [R13 + #2], @p
    ADD R0, R0, R6
    MIN16 R2, R5, R2
    FCVTS F5, R3
    FCVTS F10, R5
    FMUL F3, F6, F0
    FCVTS F9, R4
    FSUB F12, F12, F10
    FMUL F6, F6, F13
    FSUB F5, F5, F10
    ST.F [R11 + #131072], F10, @s
    MIN16 R3, R3, R4
    ST [R11 + #131104], R15, @s
    FMUL F7, F7, F12
    FMUL F4, F4, F5
    FMUL F6, F6, F12
    ST.F [R11 + #131106], F10, @s
    FMUL F8, F8, F5
    ST [R11 + #131098], R16, @s
    MIN16 R2, R2, R3
    ADD R1, R0, R1
    FSUB F9, F9, F10
    ST [R11 + #131100], R14, @s
    FMUL F2, F2, F9
    FMUL F1, F1, F5
    FMUL F0, F11, F0
    FMUL F3, F3, F9
    ADD R0, R2, #65534
    FSUB F6, F6, F8
    SHL R2, R2, #4
    FSUB F1, F1, F7
    ST.F [R11 + #131074], F6, @s
    AND R2, R2, #983040
    FMUL F0, F0, F5
    FSUB F2, F2, F4
    FSUB F0, F0, F3
    ST.F [R11 + #131110], F2, @s
    ADD R1, R1, R2
    XOR R5, R1, #524288
    ST.F [R11 + #131076], F1, @s
    ST.F [R11 + #131108], F0, @s
    AND R0, R0, #65535
    ADD R9, R0, #65536
L3:
    JOIN
    ST [R11 + #131128], R9, @s
    ST [R11 + #131096], R9, @s
    LDK R0, #16
    SHL R1, R10, #1
    ADD R0, R0, R1
    ST [R0], R5, @g
    EXIT
