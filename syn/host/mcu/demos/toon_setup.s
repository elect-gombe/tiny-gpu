; toon.cpp: a pair of triangles and its outline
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
    SHR R20, R5, #16
    FCVTS F4, R0
    FCVTS F3, R20
    FCVTS F1, R14
    FSUB F4, F4, F6
    FMUL F8, F10, F2
    FSUB F3, F3, F6
    FSUB F1, F1, F5
    FMUL F5, F10, F4
    FMUL F7, F0, F3
    FMUL F6, F1, F3
    LD R4, [R10 + #131108], @s
    FSUB F7, F7, F8
    FSUB F9, F5, F6
    CMPF.le R0, F7, #0.0
    MOV R3, #-2147450881
    ADD R15, R10, #131072
    LD R16, [R10 + #131110], @s
    CMPF.le R1, F9, #0.0
    MUL R2, R1, R4
    MUL R1, R0, R4
    MOV R19, #131072
    AND R0, R1, R2
    BNZ R0, L3, L3
    CMOV R13, R1, R12
    MAX16 R1, R12, R13
    CMOV R14, R2, R12
    MIN16 R19, R12, R13
    SHR R2, R13, #16
    SHR R3, R14, #16
    MAX16 R17, R5, R14
    MIN16 R0, R18, R2
    MAX16 R17, R1, R17
    MIN16 R1, R20, R3
    MAX16 R3, R20, R3
    ADD R17, R17, #-8
    MAX16 R2, R18, R2
    MAX16 R2, R2, R3
    MIN16 R18, R0, R1
    MIN16 R0, R5, R14
    ADD R1, R18, #7
    ADD R20, R2, #-8
    MIN16 R21, R19, R0
    ADD R2, R21, #7
    AND R0, R20, #65520
    AND R2, R2, #65520
    AND R3, R1, #65520
    AND R1, R17, #65520
    CMP.ltu R0, R0, R3
    CMP.ltu R1, R1, R2
    MOV R3, #-2147450881
    OR R0, R0, R1
    MOV R19, #131072
    BNZ R0, L3, L3
    LD R19, [R7 + #2], @p
    FRCP F12, F7
    FMUL F6, F0, F12
    LD R1, [R11 + #2], @p
    FRCP F17, F9
    SHR R0, R21, #6
    LD.F F0, [R10 + #131076], @s
    LD.F F5, [R10 + #131106], @s
    FCVTS F18, R19
    LD R3, [R8 + #2], @p
    SHL R17, R17, #10
    SHL R2, R20, #16
    AND R0, R0, #1008
    AND R2, R2, #-67108864
    AND R20, R18, #64512
    FMUL F14, F4, F17
    FMUL F23, F3, F12
    LD.F F13, [R10 + #131080], @s
    FMUL F11, F23, F0
    LD R18, [R6 + #2], @p
    LD.F F8, [R10 + #131086], @s
    FCVTS F19, R3
    FCVTS F16, R18
    FMUL F4, F2, F12
    FMUL F15, F1, F17
    FMUL F20, F3, F17
    FCVTS F30, R1
    ST.F [R10 + #131072], F30, @s
    FSUB F22, F19, F30
    LD.F F19, [R10 + #131082], @s
    FSUB F28, F16, F30
    FMUL F16, F6, F22
    FMUL F3, F10, F12
    FMUL F12, F20, F28
    FMUL F10, F10, F17
    FMUL F2, F4, F22
    FMUL F17, F15, F19
    FMUL F27, F15, F22
    LD.F F21, [R10 + #131104], @s
    FSUB F29, F18, F30
    FMUL F1, F23, F29
    FMUL F18, F4, F19
    FMUL F24, F23, F13
    FMUL F25, F14, F22
    LD.F F22, [R8 + #4], @p
    FSUB F26, F1, F2
    ST.F [R10 + #131106], F30, @s
    FMUL F2, F4, F8
    ADD R0, R0, R20
    FMUL F1, F10, F21
    AND R17, R17, #66060288
    FSUB F30, F25, F12
    FSUB F12, F24, F2
    FMUL F25, F3, F13
    FMUL F24, F6, F8
    FMUL F2, F3, F29
    LD.F F13, [R11 + #4], @p
    ST.F [R10 + #131074], F26, @s
    FSUB F16, F16, F2
    LD.F F26, [R6 + #4], @p
    FSUB F18, F11, F18
    FMUL F11, F14, F19
    FMUL F2, F10, F28
    FMUL F29, F6, F19
    FMUL F19, F14, F8
    ST.F [R10 + #131080], F18, @s
    ST [R10 + #131102], R5, @s
    FMUL F28, F20, F21
    FMUL F21, F10, F5
    ST [R10 + #131098], R12, @s
    FMUL F0, F3, F0
    FMUL F18, F20, F5
    ST.F [R10 + #131108], F30, @s
    LD.F F5, [R7 + #4], @p
    FSUB F5, F5, F13
    FSUB F17, F1, F17
    FSUB F0, F29, F0
    ST.F [R10 + #131082], F0, @s
    FSUB F27, F2, F27
    FSUB F11, F11, F28
    FSUB F22, F22, F13
    FMUL F0, F6, F22
    FMUL F6, F4, F22
    FMUL F2, F23, F5
    FMUL F3, F3, F5
    FSUB F1, F26, F13
    MIN16 R1, R1, R19
    FSUB F5, F24, F25
    FMUL F4, F15, F8
    ST.F [R10 + #131090], F13, @s
    ST.F [R10 + #131110], F27, @s
    FSUB F2, F2, F6
    FSUB F3, F0, F3
    ST.F [R10 + #131086], F12, @s
    FMUL F0, F10, F1
    ST.F [R10 + #131124], F13, @s
    FSUB F4, F21, F4
    ST.F [R10 + #131094], F3, @s
    MIN16 R5, R3, R18
    ST.F [R10 + #131092], F2, @s
    FMUL F3, F20, F1
    FSUB F2, F19, F18
    FMUL F1, F14, F22
    ST [R10 + #131104], R14, @s
    ST.F [R10 + #131088], F5, @s
    ST.F [R10 + #131122], F4, @s
    FSUB F3, F1, F3
    SHR R3, F9, #1
    ST.F [R10 + #131076], F16, @s
    ADD R2, R0, R2
    AND R0, F7, #-2147483648
    ST.F [R10 + #131114], F11, @s
    FMUL F1, F15, F22
    ST [R10 + #131100], R13, @s
    ST.F [R10 + #131126], F3, @s
    ST.F [R10 + #131120], F2, @s
    FSUB F0, F0, F1
    MIN16 R1, R1, R5
    ADD R2, R2, R17
    ST.F [R10 + #131116], F17, @s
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
    ADD R19, R0, #65536
L3:
    JOIN
    SHR R1, R4, #1
    SHR R2, F7, #31
    SHR R0, F9, #31
    AND R2, R2, R1
    AND R17, R0, R1
    OR R0, R17, R2
    BZ R0, L13, L14
    LD R5, [R7 + #2], @p
    LD R12, [R8 + #2], @p
    SHR R0, R19, #17
    SHR R1, R4, #2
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
    LD R20, [R6 + #6], @p
    LD R18, [R8 + #6], @p
    MOV R7, R11
    MOV R8, R11
    SHR R6, R20, #16
    SHR R21, R11, #16
    CMOV R8, R17, R20
    CMOV R7, R2, R1
    MAX16 R24, R18, R8
    SHR R27, R7, #16
    SHR R26, R1, #16
    MAX16 R0, R11, R7
    FCVTS F1, R18
    FCVTS F5, R21
    SHR R22, R8, #16
    MIN16 R2, R11, R7
    SHR R17, R18, #16
    MAX16 R23, R21, R27
    MAX16 R0, R0, R24
    FCVTS F0, R1
    MAX16 R25, R17, R22
    MIN16 R24, R17, R22
    ADD R22, R0, #-8
    MIN16 R1, R18, R8
    MIN16 R0, R21, R27
    FCVTS F3, R26
    MIN16 R21, R2, R1
    MIN16 R0, R0, R24
    AND R24, R22, #65520
    FCVTS F2, R20
    ADD R20, R21, #7
    MAX16 R1, R23, R25
    ADD R25, R0, #7
    ADD R2, R1, #-8
    SHL R22, R22, #10
    AND R23, R0, #64512
    FCVTS F6, R11
    AND R0, R2, #65520
    AND R1, R20, #65520
    SHL R20, R2, #16
    FSUB F0, F0, F6
    AND R2, R25, #65520
    FSUB F1, F1, F6
    CMP.ltu R0, R0, R2
    FCVTS F4, R17
    CMP.ltu R2, R24, R1
    SHR R1, R21, #6
    OR R0, R0, R2
    FCVTS F7, R6
    FSUB F3, F3, F5
    AND R20, R20, #-67108864
    FSUB F19, F7, F5
    FSUB F2, F2, F6
    FSUB F4, F4, F5
    FMUL F8, F1, F3
    FMUL F7, F2, F4
    FMUL F6, F1, F19
    FMUL F5, F0, F4
    AND R21, R1, #1008
    FSUB F5, F5, F8
    FSUB F12, F6, F7
    AND R17, R22, #66060288
    BZ R0, L7, L14
    MOV R0, #-2147450881
    BR L14
L7:
    SHR R6, R19, #16
    BZ R6, L9, L9
    LDK R0, #17
    SHL R1, R16, #6
    ADD R15, R0, R1
L9:
    JOIN
    ST [R15 + #28], R7, @g
    ST [R15 + #30], R18, @g
    FRCP F6, F12
    FCVTS F7, R12
    FCVTS F10, R13
    MOV.F F11, #1.0
    FCVTS F9, R5
    FCVTS F8, R14
    FRCP F13, F5
    FMUL F17, F4, F13
    FMUL F3, F3, F13
    FMUL F15, F1, F13
    FMUL F16, F2, F6
    FMUL F2, F0, F13
    MOV.F F14, #0.0
    FMUL F1, F1, F6
    ST.F [R15 + #44], F14, @g
    LDK F13, #19
    FSUB F18, F7, F10
    ST.F [R15 + #50], F14, @g
    FMUL F7, F3, F18
    FMUL F3, F19, F6
    AND R7, F5, #-2147483648
    FMUL F6, F4, F6
    FSUB F8, F8, F10
    MOV.F F0, #48.0
    FADD F0, F10, F0
    ST.F [R15 + #8], F14, @g
    FSUB F5, F9, F10
    LDK F9, #18
    FMUL F1, F1, F8
    ST.F [R15 + #16], F14, @g
    FMUL F4, F3, F18
    FMUL F3, F2, F18
    ST.F [R15 + #6], F9, @g
    FMUL F2, F17, F5
    ST.F [R15 + #40], F9, @g
    ST.F [R15 + #22], F14, @g
    FMUL F6, F6, F8
    MIN16 R0, R13, R5
    FSUB F2, F2, F7
    FSUB F6, F4, F6
    FMUL F4, F16, F18
    ST.F [R15 + #10], F14, @g
    FMUL F5, F15, F5
    ST.F [R15 + #36], F6, @g
    ST.F [R15 + #14], F14, @g
    FSUB F3, F3, F5
    MIN16 R1, R12, R14
    ST.F [R15 + #42], F14, @g
    MIN16 R1, R0, R1
    SHL R0, R1, #4
    ADD R0, R0, #768
    FSUB F1, F1, F4
    SHR R2, F12, #1
    ST.F [R15 + #18], F11, @g
    ST.F [R15 + #12], F13, @g
    ST.F [R15 + #54], F14, @g
    ST.F [R15 + #48], F14, @g
    ST.F [R15 + #58], F14, @g
    ST.F [R15 + #46], F13, @g
    AND R0, R0, #983040
    ADD R0, R23, R0
    ST.F [R15 + #52], F11, @g
    AND R2, R2, #1073741824
    ST.F [R15 + #4], F3, @g
    ADD R1, R1, #46
    ST [R15 + #32], R8, @g
    ST [R15 + #26], R11, @g
    ADD R0, R0, R21
    ADD R0, R0, R20
    ST.F [R15 + #2], F2, @g
    AND R1, R1, #65535
    ST.F [R15], F0, @g
    ADD R1, R1, R7
    ST.F [R15 + #20], F14, @g
    ADD R1, R1, R2
    ST.F [R15 + #38], F1, @g
    ADD R0, R0, R17
    ADD R2, R1, #65536
    XOR R1, R0, #524288
    ST.F [R15 + #34], F0, @g
    BZ R6, L11, L14
    ST [R15 + #24], R2, @g
    MOV R0, R1
    ST [R15 + #56], R2, @g
    BR L14
L11:
    MOV R0, #-2147450881
    MOV R19, R2
    MOV R3, R1
    BR L14
L12:
    MOV R0, #-2147450881
    BR L14
L13:
    MOV R0, #-2147450881
L14:
    JOIN
    ST [R10 + #131128], R19, @s
    ST [R10 + #131096], R19, @s
    SHL R2, R9, #1
    LDK R1, #16
    ADD R2, R1, R2
    SHR R1, R4, #2
    ST [R2], R3, @g
    BZ R1, L16, L16
    LDK R1, #20
    SHL R2, R16, #1
    ADD R1, R1, R2
    ST [R1], R0, @g
L16:
    JOIN
    EXIT
