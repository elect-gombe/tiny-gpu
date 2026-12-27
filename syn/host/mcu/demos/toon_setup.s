; toon.c: a pair of triangles and its outline
; SHC_SEED=3 python3 tools/shc/shc.py shaders/toon.cpp -f toon_setup -o syn/host/mcu/demos/toon_setup.s
    SHL R0, R29, #2
    ADD R9, R0, R31
    SHL R10, R9, #6
    LD R1, [R10 + #131072], @s
    AND R11, R1, #65535
    LD R0, [R10 + #131074], @s
    LD R12, [R11], @p
    SHR R7, R1, #16
    AND R8, R0, #65535
    LD R13, [R7], @p
    SHR R6, R0, #16
    LD R5, [R8], @p
    SHR R18, R12, #16
    FCVTS F5, R12
    FCVTS F0, R13
    FCVTS F2, R5
    SHR R0, R13, #16
    LD R14, [R6], @p
    FCVTS F6, R18
    FCVTS F1, R0
    SHR R0, R14, #16
    FSUB F10, F2, F5
    FSUB F0, F0, F5
    FSUB F2, F1, F6
    SHR R19, R5, #16
    FCVTS F4, R0
    FCVTS F3, R19
    FCVTS F1, R14
    FSUB F4, F4, F6
    FMUL F8, F10, F2
    FSUB F3, F3, F6
    FSUB F1, F1, F5
    FMUL F5, F10, F4
    FMUL F7, F0, F3
    FMUL F6, F1, F3
    LD R15, [R10 + #131108], @s
    FSUB F7, F7, F8
    FSUB F9, F5, F6
    CMPF.le R0, F7, #0.0
    MOV R3, #-2147450881
    ADD R4, R10, #131072
    LD R16, [R10 + #131110], @s
    CMPF.le R1, F9, #0.0
    MUL R2, R15, R1
    MUL R1, R15, R0
    MOV R20, #131072
    AND R0, R1, R2
    BNZ R0, L3, L3
    CMOV R13, R1, R12
    MAX16 R1, R12, R13
    CMOV R14, R2, R12
    MIN16 R20, R12, R13
    SHR R2, R13, #16
    SHR R3, R14, #16
    MAX16 R17, R5, R14
    MIN16 R0, R18, R2
    MAX16 R17, R1, R17
    MIN16 R1, R19, R3
    MAX16 R3, R19, R3
    ADD R17, R17, #-8
    MAX16 R2, R18, R2
    MAX16 R2, R2, R3
    MIN16 R18, R0, R1
    MIN16 R0, R5, R14
    ADD R1, R18, #7
    ADD R19, R2, #-8
    MIN16 R21, R20, R0
    ADD R2, R21, #7
    AND R0, R19, #65520
    AND R2, R2, #65520
    AND R3, R1, #65520
    AND R1, R17, #65520
    CMP.ltu R0, R0, R3
    CMP.ltu R1, R1, R2
    MOV R3, #-2147450881
    OR R0, R0, R1
    MOV R20, #131072
    BNZ R0, L3, L3
    LD R20, [R7 + #2], @p
    FRCP F12, F7
    FMUL F6, F0, F12
    LD R1, [R11 + #2], @p
    FRCP F8, F9
    SHR R0, R21, #6
    LD.F F0, [R10 + #131076], @s
    LD.F F14, [R10 + #131106], @s
    FCVTS F21, R20
    LD R3, [R8 + #2], @p
    SHL R17, R17, #10
    SHL R2, R19, #16
    AND R0, R0, #1008
    AND R2, R2, #-67108864
    AND R19, R18, #64512
    FMUL F15, F4, F8
    FMUL F24, F3, F12
    LD.F F11, [R10 + #131080], @s
    FMUL F17, F24, F0
    LD R18, [R6 + #2], @p
    LD.F F22, [R10 + #131086], @s
    FCVTS F16, R3
    FCVTS F4, R18
    FMUL F5, F2, F12
    FMUL F13, F1, F8
    FMUL F20, F3, F8
    FCVTS F26, R1
    ST.F [R10 + #131072], F26, @s
    FSUB F23, F16, F26
    LD.F F18, [R10 + #131082], @s
    FSUB F3, F4, F26
    FMUL F16, F6, F23
    FMUL F27, F10, F12
    FMUL F4, F20, F3
    FMUL F8, F10, F8
    FMUL F2, F5, F23
    FMUL F28, F13, F18
    FMUL F12, F13, F23
    LD.F F19, [R10 + #131104], @s
    FSUB F30, F21, F26
    FMUL F1, F24, F30
    FMUL F21, F5, F18
    FMUL F10, F24, F11
    FMUL F25, F15, F23
    LD.F F29, [R8 + #4], @p
    FSUB F23, F1, F2
    ST.F [R10 + #131106], F26, @s
    FMUL F2, F5, F22
    ADD R0, R0, R19
    FMUL F1, F8, F19
    AND R17, R17, #66060288
    FSUB F4, F25, F4
    FSUB F10, F10, F2
    FMUL F26, F27, F11
    FMUL F25, F6, F22
    FMUL F2, F27, F30
    LD.F F11, [R11 + #4], @p
    ST.F [R10 + #131074], F23, @s
    FSUB F16, F16, F2
    LD.F F23, [R6 + #4], @p
    FSUB F17, F17, F21
    FMUL F21, F15, F18
    FMUL F3, F8, F3
    FMUL F2, F6, F18
    FMUL F18, F15, F22
    ST.F [R10 + #131080], F17, @s
    ST [R10 + #131102], R5, @s
    FMUL F30, F20, F19
    FMUL F17, F8, F14
    ST [R10 + #131098], R12, @s
    FMUL F0, F27, F0
    FMUL F19, F20, F14
    ST.F [R10 + #131108], F4, @s
    LD.F F4, [R7 + #4], @p
    FSUB F4, F4, F11
    FSUB F14, F1, F28
    FSUB F0, F2, F0
    ST.F [R10 + #131082], F0, @s
    FSUB F28, F3, F12
    FSUB F12, F21, F30
    FSUB F21, F29, F11
    FMUL F0, F6, F21
    FMUL F6, F5, F21
    FMUL F2, F24, F4
    FMUL F3, F27, F4
    FSUB F1, F23, F11
    MIN16 R1, R1, R20
    FSUB F5, F25, F26
    FMUL F4, F13, F22
    ST.F [R10 + #131090], F11, @s
    ST.F [R10 + #131110], F28, @s
    FSUB F2, F2, F6
    FSUB F3, F0, F3
    ST.F [R10 + #131086], F10, @s
    FMUL F0, F8, F1
    ST.F [R10 + #131124], F11, @s
    FSUB F4, F17, F4
    ST.F [R10 + #131094], F3, @s
    MIN16 R5, R3, R18
    ST.F [R10 + #131092], F2, @s
    FMUL F3, F20, F1
    FSUB F2, F18, F19
    FMUL F1, F15, F21
    ST [R10 + #131104], R14, @s
    ST.F [R10 + #131088], F5, @s
    ST.F [R10 + #131122], F4, @s
    FSUB F3, F1, F3
    SHR R3, F9, #1
    ST.F [R10 + #131076], F16, @s
    ADD R2, R0, R2
    AND R0, F7, #-2147483648
    ST.F [R10 + #131114], F12, @s
    FMUL F1, F13, F21
    ST [R10 + #131100], R13, @s
    ST.F [R10 + #131126], F3, @s
    ST.F [R10 + #131120], F2, @s
    FSUB F0, F0, F1
    MIN16 R1, R1, R5
    ADD R2, R2, R17
    ST.F [R10 + #131116], F14, @s
    SHL R5, R1, #4
    ADD R1, R1, #65534
    AND R5, R5, #983040
    AND R3, R3, #1073741824
    ADD R2, R2, R5
    AND R1, R1, #65535
    ADD R0, R0, R3
    XOR R3, R2, #524288
    ST.F [R10 + #131130], F0, @s
    ADD R0, R0, R1
    ADD R20, R0, #65536
L3:
    JOIN
    SHR R1, R15, #1
    SHR R2, F7, #31
    SHR R0, F9, #31
    AND R2, R2, R1
    AND R17, R0, R1
    OR R0, R17, R2
    BZ R0, L13, L14
    LD R5, [R7 + #2], @p
    LD R12, [R8 + #2], @p
    SHR R0, R20, #17
    SHR R1, R15, #2
    OR R0, R0, R1
    LD R13, [R11 + #2], @p
    OR R1, R5, R13
    LD R14, [R6 + #2], @p
    OR R1, R1, R12
    OR R1, R1, R14
    SHR R1, R1, #16
    AND R0, R0, R1
    BZ R0, L12, L14
    LD R11, [R11 + #6], @p
    LD R1, [R7 + #6], @p
    LD R23, [R6 + #6], @p
    LD R7, [R8 + #6], @p
    MOV R8, R11
    MOV R18, R11
    SHR R6, R23, #16
    SHR R26, R11, #16
    CMOV R18, R17, R23
    CMOV R8, R2, R1
    MAX16 R24, R7, R18
    SHR R2, R8, #16
    SHR R22, R1, #16
    MAX16 R0, R11, R8
    FCVTS F2, R7
    FCVTS F3, R26
    SHR R21, R18, #16
    MIN16 R27, R11, R8
    SHR R19, R7, #16
    MAX16 R17, R26, R2
    MAX16 R0, R0, R24
    FCVTS F0, R1
    MAX16 R25, R19, R21
    MIN16 R24, R19, R21
    ADD R21, R0, #-8
    MIN16 R1, R7, R18
    MIN16 R0, R26, R2
    FCVTS F1, R22
    MIN16 R22, R27, R1
    MIN16 R0, R0, R24
    AND R24, R21, #65520
    FCVTS F4, R23
    ADD R23, R22, #7
    MAX16 R1, R17, R25
    ADD R25, R0, #7
    ADD R2, R1, #-8
    SHL R17, R21, #10
    AND R21, R0, #64512
    FCVTS F5, R11
    AND R0, R2, #65520
    AND R1, R23, #65520
    SHL R23, R2, #16
    FSUB F0, F0, F5
    AND R2, R25, #65520
    FSUB F10, F2, F5
    CMP.ltu R0, R0, R2
    FCVTS F2, R19
    CMP.ltu R2, R24, R1
    SHR R1, R22, #6
    OR R0, R0, R2
    FCVTS F6, R6
    FSUB F1, F1, F3
    AND R19, R23, #-67108864
    FSUB F14, F6, F3
    FSUB F15, F4, F5
    FSUB F17, F2, F3
    FMUL F5, F10, F1
    FMUL F4, F15, F17
    FMUL F3, F10, F14
    FMUL F2, F0, F17
    AND R22, R1, #1008
    FSUB F2, F2, F5
    FSUB F13, F3, F4
    AND R17, R17, #66060288
    BZ R0, L7, L14
    MOV R0, #-2147450881
    BR L14
L7:
    SHR R6, R20, #16
    BZ R6, L9, L9
    LDK R1, #17
    SHL R0, R16, #6
    ADD R4, R0, R1
L9:
    JOIN
    MOV.F F11, #0.0
    ST.F [R4 + #50], F11, @g
    FCVTS F6, R12
    FRCP F3, F2
    LDK F9, #18
    ST.F [R4 + #44], F11, @g
    ST [R4 + #30], R7, @g
    MOV.F F4, #48.0
    FCVTS F7, R13
    FADD F18, F7, F4
    FMUL F4, F1, F3
    LDK F12, #19
    FMUL F8, F0, F3
    AND R7, F2, #-2147483648
    FMUL F0, F17, F3
    ST.F [R4 + #40], F9, @g
    FMUL F16, F10, F3
    FCVTS F5, R14
    FRCP F3, F13
    FSUB F6, F6, F7
    MOV.F F1, #1.0
    FMUL F8, F8, F6
    FCVTS F2, R5
    MIN16 R0, R13, R5
    ST.F [R4], F18, @g
    ST.F [R4 + #52], F1, @g
    MIN16 R1, R12, R14
    FSUB F5, F5, F7
    FMUL F4, F4, F6
    ST [R4 + #26], R11, @g
    MIN16 R1, R0, R1
    ST.F [R4 + #22], F11, @g
    ST.F [R4 + #48], F11, @g
    FSUB F2, F2, F7
    ST.F [R4 + #58], F11, @g
    FMUL F0, F0, F2
    FSUB F0, F0, F4
    FMUL F4, F17, F3
    ST.F [R4 + #18], F1, @g
    ADD R0, R1, #46
    FMUL F1, F14, F3
    SHL R1, R1, #4
    FMUL F7, F15, F3
    ST.F [R4 + #10], F11, @g
    ST.F [R4 + #34], F18, @g
    ADD R1, R1, #768
    AND R2, R1, #983040
    FMUL F3, F10, F3
    FMUL F7, F7, F6
    ST.F [R4 + #12], F12, @g
    ST [R4 + #32], R18, @g
    FMUL F3, F3, F5
    FSUB F3, F3, F7
    FMUL F1, F1, F6
    FMUL F2, F16, F2
    ST.F [R4 + #54], F11, @g
    FMUL F4, F4, F5
    ST.F [R4 + #20], F11, @g
    SHR R1, F13, #1
    FSUB F1, F1, F4
    ADD R2, R21, R2
    ADD R2, R2, R22
    ADD R2, R2, R19
    ADD R2, R2, R17
    ST [R4 + #28], R8, @g
    XOR R2, R2, #524288
    ST.F [R4 + #8], F11, @g
    FSUB F2, F8, F2
    AND R1, R1, #1073741824
    ST.F [R4 + #38], F3, @g
    ST.F [R4 + #4], F2, @g
    ST.F [R4 + #36], F1, @g
    ST.F [R4 + #46], F12, @g
    AND R0, R0, #65535
    ADD R0, R0, R7
    ST.F [R4 + #2], F0, @g
    ST.F [R4 + #6], F9, @g
    ADD R0, R0, R1
    ST.F [R4 + #42], F11, @g
    ST.F [R4 + #16], F11, @g
    ADD R1, R0, #65536
    ST.F [R4 + #14], F11, @g
    BZ R6, L11, L14
    ST [R4 + #24], R1, @g
    MOV R0, R2
    ST [R4 + #56], R1, @g
    BR L14
L11:
    MOV R0, #-2147450881
    MOV R20, R1
    MOV R3, R2
    BR L14
L12:
    MOV R0, #-2147450881
    BR L14
L13:
    MOV R0, #-2147450881
L14:
    JOIN
    ST [R10 + #131128], R20, @s
    LDK R2, #16
    SHL R1, R9, #1
    ST [R10 + #131096], R20, @s
    ADD R1, R1, R2
    ST [R1], R3, @g
    SHR R1, R15, #2
    BZ R1, L16, L16
    LDK R2, #20
    SHL R1, R16, #1
    ADD R1, R1, R2
    ST [R1], R0, @g
L16:
    JOIN
    EXIT
