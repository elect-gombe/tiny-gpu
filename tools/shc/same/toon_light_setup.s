; toon.cpp with SHADOW=1: the pairs of the coarse model as the light sees them (shaders/toon.cpp: toon_light_setup), made by tools/spv
    MUL R0, R29, #4
    ADD R9, R0, R31
    SHL R0, R9, #6
    LD R1, [R0 + #131072], @g
    LD R0, [R0 + #131074], @g
    AND R10, R1, #65535
    SHR R8, R1, #16
    AND R11, R0, #65535
    SHR R4, R0, #16
    LD R5, [R10], @g
    LD R7, [R8], @g
    LD R6, [R11], @g
    LD R12, [R4], @g
    FCVTS F7, R5
    SHR R18, R5, #16
    FCVTS F1, R18
    FCVTS F6, R7
    SHR R0, R7, #16
    FCVTS F0, R0
    FCVTS F4, R6
    SHR R19, R6, #16
    FCVTS F5, R19
    FCVTS F2, R12
    SHR R0, R12, #16
    FCVTS F3, R0
    FSUB F2, F2, F7
    FSUB F3, F3, F1
    FSUB F4, F4, F7
    FSUB F5, F5, F1
    FSUB F6, F6, F7
    FSUB F7, F0, F1
    FMUL F0, F6, F5
    FMUL F1, F7, F4
    FSUB F1, F0, F1
    FMUL F0, F4, F3
    FMUL F8, F5, F2
    FSUB F0, F0, F8
    CMPF.le R1, F1, #0.0
    CMPF.le R2, F0, #0.0
    MOV R13, #-2147450881
    MOV R14, #131072
    AND R0, R1, R2
    BNZ R0, L3, L3
    CMOV R7, R1, R5
    CMOV R12, R2, R5
    SHR R0, R7, #16
    SHR R1, R12, #16
    MIN16 R2, R5, R7
    MIN16 R3, R6, R12
    MIN16 R15, R2, R3
    MAX16 R2, R5, R7
    MAX16 R3, R6, R12
    MAX16 R2, R2, R3
    ADD R16, R2, #-8
    MIN16 R2, R18, R0
    MIN16 R3, R19, R1
    MIN16 R17, R2, R3
    MAX16 R0, R18, R0
    MAX16 R1, R19, R1
    MAX16 R0, R0, R1
    ADD R1, R0, #-8
    AND R0, R16, #65520
    ADD R2, R15, #7
    AND R2, R2, #65520
    CMP.ltu R0, R0, R2
    AND R2, R1, #65520
    ADD R3, R17, #7
    AND R3, R3, #65520
    CMP.ltu R2, R2, R3
    OR R0, R0, R2
    BNZ R0, L3, L3
    SHL R0, R1, #16
    AND R14, R0, #-67108864
    SHL R0, R16, #10
    AND R1, R0, #66060288
    AND R3, R17, #64512
    SHR R0, R15, #6
    AND R13, R0, #1008
    LD R0, [R10 + #2], @g
    LD R8, [R8 + #2], @g
    LD R2, [R11 + #2], @g
    LD R4, [R4 + #2], @g
    FCVTS F8, R0
    FCVTS F15, R8
    FCVTS F14, R2
    FCVTS F13, R4
    FRCP F1, F1
    FMUL F12, F1, F5
    FMUL F11, F1, F7
    FMUL F10, F1, F6
    FMUL F9, F1, F4
    FRCP F0, F0
    FMUL F6, F0, F3
    FMUL F5, F0, F5
    FMUL F3, F0, F4
    FMUL F2, F0, F2
    FSUB F7, F15, F8
    FSUB F1, F14, F8
    FSUB F0, F13, F8
    SHL R10, R9, #6
    ST.F [R10 + #131072], F8, @g
    FMUL F4, F7, F12
    FMUL F11, F1, F11
    FSUB F4, F4, F11
    ST.F [R10 + #131074], F4, @g
    FMUL F4, F1, F10
    FMUL F7, F7, F9
    FSUB F4, F4, F7
    ST.F [R10 + #131076], F4, @g
    ST.F [R10 + #131106], F8, @g
    FMUL F4, F1, F6
    FMUL F5, F0, F5
    FSUB F4, F4, F5
    ST.F [R10 + #131108], F4, @g
    FMUL F0, F0, F3
    FMUL F1, F1, F2
    FSUB F0, F0, F1
    ST.F [R10 + #131110], F0, @g
    ST [R10 + #131098], R5, @g
    ST [R10 + #131100], R7, @g
    ST [R10 + #131102], R6, @g
    ST [R10 + #131104], R12, @g
    MIN16 R0, R0, R8
    MIN16 R2, R2, R4
    MIN16 R0, R0, R2
    SHL R2, R0, #4
    AND R2, R2, #983040
    ADD R1, R1, R13
    ADD R1, R1, R3
    ADD R1, R1, R14
    ADD R1, R1, R2
    XOR R13, R1, #524288
    ADD R0, R0, #65534
    AND R0, R0, #65535
    ADD R14, R0, #65536
L3:
    JOIN
    SHL R0, R9, #6
    ST [R0 + #131128], R14, @g
    ST [R0 + #131096], R14, @g
    SHL R0, R9, #1
    LDK R1, #16
    ADD R0, R0, R1
    ST [R0], R13, @g
    EXIT
