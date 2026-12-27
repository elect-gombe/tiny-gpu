; toon.c with SREC=1: a pair of triangles and its outline
; SHC_SEED=1 python3 tools/shc/shc.py shaders/toon.cpp -D SREC=1 -f toon_setup -o syn/host/mcu/demos/toon_setup_srec.s
    SHL R0, R29, #2
    ADD R9, R0, R31
    SHL R10, R9, #6
    LD R0, [R10 + #131072], @s
    SHR R11, R0, #16
    LD R12, [R11], @p
    LD R1, [R10 + #131074], @s
    AND R6, R0, #65535
    SHR R0, R12, #16
    LD R7, [R6], @p
    AND R8, R1, #65535
    SHR R17, R7, #16
    LD R13, [R8], @p
    SHR R14, R1, #16
    ADD R5, R10, #131072
    FCVTS F4, R0
    LD R15, [R14], @p
    FCVTS F0, R12
    SHR R21, R13, #16
    FCVTS F6, R7
    FCVTS F5, R17
    LD R4, [R10 + #131108], @s
    SHR R0, R15, #16
    FCVTS F1, R13
    FSUB F0, F0, F6
    FCVTS F2, R15
    FCVTS F3, R21
    FCVTS F7, R0
    FSUB F1, F1, F6
    FSUB F3, F3, F5
    FSUB F14, F7, F5
    FSUB F2, F2, F6
    FSUB F23, F4, F5
    FMUL F6, F0, F3
    FMUL F5, F2, F3
    FMUL F7, F1, F23
    FMUL F4, F1, F14
    MOV R22, #-2147450881
    MOV R3, #131072
    FSUB F7, F6, F7
    FSUB F8, F4, F5
    LD R16, [R10 + #131110], @s
    CMPF.le R1, F7, #0.0
    CMPF.le R0, F8, #0.0
    MUL R1, R4, R1
    MUL R2, R4, R0
    AND R0, R1, R2
    BNZ R0, L3, L3
    CMOV R15, R2, R7
    CMOV R12, R1, R7
    MOV R3, #131072
    MAX16 R2, R13, R15
    SHR R22, R12, #16
    MIN16 R19, R13, R15
    MIN16 R18, R7, R12
    MAX16 R0, R7, R12
    SHR R24, R15, #16
    MIN16 R1, R17, R22
    MAX16 R0, R0, R2
    MIN16 R2, R21, R24
    MIN16 R18, R18, R19
    MIN16 R19, R1, R2
    ADD R1, R19, #7
    ADD R20, R0, #-8
    ADD R0, R18, #7
    AND R23, R1, #65520
    MAX16 R2, R21, R24
    MAX16 R1, R17, R22
    MAX16 R2, R1, R2
    AND R1, R20, #65520
    ADD R21, R2, #-8
    AND R2, R0, #65520
    AND R0, R21, #65520
    CMP.ltu R1, R1, R2
    CMP.ltu R0, R0, R23
    MOV R22, #-2147450881
    OR R0, R0, R1
    BNZ R0, L3, L3
    SHR R0, R18, #6
    LD R17, [R11 + #4], @p
    AND R2, R0, #1008
    LD R1, [R6 + #2], @p
    FRCP F11, F7
    AND R18, R19, #64512
    LD.F F22, [R10 + #131076], @s
    LD R22, [R11 + #2], @p
    SHL R19, R20, #10
    SHL R0, R21, #16
    FCVTS F20, R1
    FRCP F19, F8
    LD R28, [R14 + #4], @p
    LD.F F21, [R10 + #131104], @s
    FMUL F5, F3, F11
    FMUL F9, F2, F19
    LD.F F13, [R10 + #131082], @s
    ADD R3, R10, #42
    FMUL F15, F0, F11
    FMUL F18, F3, F19
    LD R23, [R6 + #4], @p
    LD R26, [R14 + #2], @p
    FCVTS F0, R22
    FMUL F12, F9, F13
    FMUL F6, F1, F11
    FMUL F10, F1, F19
    MOV R27, R10
    LD R25, [R8 + #2], @p
    FSUB F27, F0, F20
    MIN16 R24, R1, R22
    FCVTS F0, R25
    FCVTS F1, R26
    FSUB F4, F1, F20
    FSUB F16, F0, F20
    FMUL F3, F18, F4
    BITS.F F17, R23
    FMUL F14, F14, F19
    AND R22, R0, #-67108864
    FMUL F19, F23, F11
    FMUL F0, F5, F27
    FMUL F23, F5, F22
    FMUL F1, F19, F16
    FMUL F11, F15, F13
    FMUL F2, F14, F16
    FMUL F26, F15, F16
    FMUL F4, F10, F4
    FMUL F25, F6, F22
    FSUB F3, F2, F3
    ADD R18, R2, R18
    FSUB F22, F0, F1
    LD R21, [R8 + #4], @p
    AND R19, R19, #66060288
    AND R20, R17, R23
    FMUL F24, F10, F21
    FMUL F2, F9, F16
    FMUL F0, F19, F13
    FMUL F1, F6, F27
    ST.F [R10 + #131108], F3, @s
    FSUB F16, F4, F2
    FSUB F3, F26, F1
    FMUL F4, F18, F21
    LD.F F1, [R10 + #131080], @s
    FSUB F2, F11, F25
    FSUB F0, F23, F0
    ST.F [R10 + #131082], F2, @s
    FMUL F2, F14, F13
    LD.F F11, [R10 + #131106], @s
    FSUB F4, F2, F4
    FSUB F2, F24, F12
    FMUL F13, F5, F1
    ST.F [R10 + #131114], F4, @s
    ST.F [R10 + #131076], F3, @s
    ST.F [R10 + #131110], F16, @s
    ST.F [R10 + #131074], F22, @s
    OR R0, R17, R23
    ST.F [R10 + #131116], F2, @s
    FMUL F16, F6, F1
    OR R0, R0, R21
    ST.F [R10 + #131106], F20, @s
    MOV R23, R10
    OR R0, R0, R28
    SHR R1, R0, #31
    AND R0, R0, #2147483647
    CMP.eq R2, R0, #0
    XOR R1, R1, #1
    AND R0, R20, R21
    OR R2, R2, R1
    ST.F [R10 + #131080], F0, @s
    LD.F F12, [R10 + #131086], @s
    AND R0, R0, R28
    ST.F [R10 + #131072], F20, @s
    SHR R1, R0, #31
    XOR R0, R2, #-1
    AND R0, R1, R0
    SHL R20, R0, #1
    BITS.F F0, R21
    BITS.F F1, R28
    ADD R28, R10, #-30
    AND R21, F7, #-2147483648
    BITS.F F2, R17
    OR R0, R1, R2
    FSUB F2, F2, F17
    FSUB F1, F1, F17
    CMOV R27, R0, R3
    ST.F [R27 + #131090], F17, @s
    FSUB F3, F0, F17
    ST.F [R10 + #131124], F17, @s
    FMUL F4, F5, F2
    FMUL F0, F14, F3
    FMUL F17, F18, F11
    FMUL F6, F6, F2
    ADD R20, R20, R2
    FMUL F2, F15, F3
    FMUL F5, F19, F3
    CMOV R23, R0, R28
    FSUB F4, F4, F5
    ST.F [R27 + #131092], F4, @s
    FMUL F4, F10, F1
    FMUL F5, F9, F3
    FMUL F3, F19, F12
    FMUL F1, F18, F1
    FSUB F2, F2, F6
    FSUB F4, F4, F5
    FSUB F1, F0, F1
    FMUL F0, F15, F12
    ST.F [R10 + #131130], F4, @s
    ST.F [R10 + #131126], F1, @s
    FSUB F4, F0, F16
    FMUL F0, F10, F11
    FMUL F1, F14, F12
    FSUB F3, F13, F3
    ST.F [R10 + #131094], F2, @s
    FSUB F1, F1, F17
    FMUL F2, F9, F12
    ST.F [R10 + #131088], F4, @s
    SHR R0, F8, #1
    ST.F [R10 + #131086], F3, @s
    FSUB F0, F0, F2
    ST.F [R23 + #131120], F1, @s
    MIN16 R1, R25, R26
    SHL R17, R20, #18
    MIN16 R2, R24, R1
    AND R0, R0, #1073741824
    ST.F [R23 + #131122], F0, @s
    ST [R10 + #131102], R13, @s
    SHL R3, R2, #4
    ADD R1, R18, R22
    ADD R1, R1, R19
    ADD R0, R21, R0
    AND R3, R3, #983040
    ST [R10 + #131100], R12, @s
    ADD R1, R1, R3
    ST [R10 + #131098], R7, @s
    ADD R2, R2, #65534
    ADD R1, R1, R20
    AND R2, R2, #65535
    ST [R10 + #131104], R15, @s
    ADD R0, R0, R2
    XOR R22, R1, #524288
    ADD R0, R0, R17
    ADD R3, R0, #65536
L3:
    JOIN
    SHR R2, F8, #31
    SHR R1, R4, #1
    SHR R0, F7, #31
    AND R17, R2, R1
    AND R18, R0, R1
    OR R0, R17, R18
    BZ R0, L13, L14
    LD R15, [R6 + #2], @p
    LD R12, [R8 + #2], @p
    LD R7, [R11 + #2], @p
    SHR R0, R3, #17
    OR R1, R7, R15
    LD R13, [R14 + #2], @p
    SHR R2, R4, #2
    OR R0, R0, R2
    OR R1, R1, R12
    OR R1, R1, R13
    SHR R1, R1, #16
    AND R0, R0, R1
    BZ R0, L12, L14
    LD R20, [R14 + #6], @p
    LD R14, [R8 + #6], @p
    LD R2, [R11 + #6], @p
    LD R8, [R6 + #6], @p
    MOV R11, R8
    MOV R19, R8
    CMOV R11, R18, R2
    CMOV R19, R17, R20
    SHR R23, R14, #16
    MIN16 R0, R8, R11
    MIN16 R1, R14, R19
    MIN16 R27, R0, R1
    SHR R17, R8, #16
    SHR R28, R11, #16
    SHR R18, R20, #16
    MAX16 R24, R14, R19
    MAX16 R0, R8, R11
    FCVTS F6, R8
    SHR R6, R19, #16
    MIN16 R21, R23, R6
    MIN16 R1, R17, R28
    MAX16 R0, R0, R24
    MAX16 R26, R23, R6
    ADD R24, R0, #-8
    ADD R25, R27, #7
    FCVTS F7, R20
    SHR R6, R2, #16
    MAX16 R0, R17, R28
    SHR R20, R27, #6
    MAX16 R0, R0, R26
    MIN16 R1, R1, R21
    ADD R21, R0, #-8
    FCVTS F0, R23
    FCVTS F1, R6
    ADD R0, R1, #7
    FCVTS F5, R2
    AND R23, R1, #64512
    AND R1, R24, #65520
    SHL R24, R24, #10
    AND R6, R0, #65520
    AND R2, R25, #65520
    AND R0, R21, #65520
    CMP.ltu R0, R0, R6
    CMP.ltu R1, R1, R2
    SHL R2, R21, #16
    FCVTS F4, R14
    FCVTS F3, R18
    FCVTS F2, R17
    AND R17, R2, #-67108864
    FSUB F4, F4, F6
    FSUB F1, F1, F2
    AND R20, R20, #1008
    FSUB F14, F7, F6
    FSUB F15, F5, F6
    FSUB F3, F3, F2
    AND R18, R24, #66060288
    FSUB F2, F0, F2
    FMUL F6, F15, F2
    FMUL F5, F14, F2
    FMUL F7, F4, F1
    FMUL F0, F4, F3
    OR R0, R0, R1
    FSUB F17, F6, F7
    FSUB F0, F0, F5
    BZ R0, L7, L14
    MOV R0, #-2147450881
    BR L14
L7:
    SHR R6, R3, #16
    BZ R6, L9, L9
    LDK R1, #17
    SHL R0, R16, #6
    ADD R5, R0, R1
L9:
    JOIN
    FCVTS F7, R7
    FRCP F13, F0
    ST [R5 + #26], R19, @g
    FCVTS F10, R15
    FRCP F11, F17
    MOV.F F5, #48.0
    ST [R5 + #30], R14, @g
    ST [R5 + #28], R11, @g
    FADD F16, F10, F5
    FCVTS F5, R13
    FMUL F8, F1, F11
    FMUL F3, F3, F13
    FSUB F6, F5, F10
    MIN16 R2, R12, R13
    FCVTS F9, R12
    FMUL F1, F4, F11
    FMUL F5, F4, F13
    FSUB F9, F9, F10
    FSUB F4, F7, F10
    FMUL F12, F2, F13
    FMUL F10, F3, F9
    FMUL F7, F1, F4
    SHR R11, F0, #1
    FMUL F1, F2, F11
    FMUL F0, F14, F13
    FMUL F3, F0, F9
    FMUL F2, F12, F6
    MIN16 R0, R15, R7
    FMUL F0, F15, F11
    FMUL F0, F0, F9
    AND R1, F17, #-2147483648
    FSUB F2, F10, F2
    MIN16 R0, R0, R2
    ST.F [R5 + #20], F2, @g
    SHL R2, R0, #4
    ADD R2, R2, #768
    ST.F [R5 + #18], F16, @g
    FMUL F2, F8, F9
    FSUB F0, F0, F7
    ST.F [R5 + #4], F0, @g
    FMUL F0, F5, F6
    AND R2, R2, #983040
    ADD R2, R23, R2
    ST [R5 + #6], R8, @g
    ADD R0, R0, #46
    ADD R2, R2, R20
    ST.F [R5], F16, @g
    AND R0, R0, #65535
    FMUL F1, F1, F4
    ADD R2, R2, R17
    ADD R2, R2, R18
    XOR R2, R2, #524291
    ADD R0, R0, R1
    FSUB F0, F0, F3
    FSUB F1, F1, F2
    AND R1, R11, #1073741824
    ADD R0, R0, R1
    ST.F [R5 + #2], F1, @g
    ST.F [R5 + #22], F0, @g
    ADD R1, R0, #851968
    BZ R6, L11, L14
    ST [R5 + #24], R1, @g
    MOV R0, R2
    BR L14
L11:
    MOV R0, #-2147450881
    MOV R3, R1
    MOV R22, R2
    BR L14
L12:
    MOV R0, #-2147450881
    BR L14
L13:
    MOV R0, #-2147450881
L14:
    JOIN
    ST [R10 + #131128], R3, @s
    LDK R5, #16
    SHR R1, R4, #2
    ST [R10 + #131096], R3, @s
    SHL R2, R9, #1
    ADD R2, R2, R5
    ST [R2], R22, @g
    BZ R1, L16, L16
    LDK R2, #20
    SHL R1, R16, #1
    ADD R1, R1, R2
    ST [R1], R0, @g
L16:
    JOIN
    EXIT
