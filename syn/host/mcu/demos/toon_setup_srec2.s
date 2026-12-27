; toon.c with SREC=2: a pair of triangles and its outline
; SHC_SEED=1 python3 tools/shc/shc.py shaders/toon.cpp -D SREC=2 -f toon_setup -o syn/host/mcu/demos/toon_setup_srec2.s
    SHL R0, R29, #2
    ADD R10, R0, R31
    SHL R11, R10, #6
    LD R0, [R11 + #131072], @s
    ADD R9, R11, #131072
    AND R12, R0, #65535
    SHR R8, R0, #16
    LD R0, [R11 + #131074], @s
    LD R7, [R12], @p
    AND R13, R0, #65535
    MOV R3, #-2147450881
    SHR R5, R0, #16
    LD R6, [R8], @p
    SHR R21, R7, #16
    LD R4, [R13], @p
    FCVTS F3, R7
    FCVTS F6, R6
    LD R14, [R5], @p
    SHR R0, R6, #16
    SHR R20, R4, #16
    FCVTS F5, R4
    SHR R1, R14, #16
    FCVTS F2, R14
    FCVTS F1, R20
    FCVTS F4, R21
    FCVTS F7, R1
    LD R15, [R11 + #131086], @s
    FCVTS F0, R0
    FSUB F14, F7, F4
    FSUB F19, F6, F3
    FSUB F0, F0, F4
    FSUB F10, F5, F3
    FSUB F1, F1, F4
    FSUB F20, F2, F3
    FMUL F4, F19, F1
    FMUL F3, F20, F1
    FMUL F2, F10, F14
    FMUL F5, F10, F0
    MOV R19, #131072
    FSUB F8, F4, F5
    FSUB F9, F2, F3
    SHR R16, R15, #3
    CMPF.le R1, F8, #0.0
    CMPF.le R0, F9, #0.0
    MUL R1, R15, R1
    MUL R2, R15, R0
    AND R0, R1, R2
    BNZ R0, L3, L3
    CMOV R6, R1, R7
    CMOV R14, R2, R7
    SHR R2, R6, #16
    SHR R1, R14, #16
    MAX16 R0, R21, R2
    MIN16 R3, R20, R1
    MAX16 R17, R7, R6
    MAX16 R18, R4, R14
    MIN16 R2, R21, R2
    MIN16 R19, R4, R14
    MAX16 R1, R20, R1
    MAX16 R18, R17, R18
    MIN16 R17, R7, R6
    ADD R18, R18, #-8
    MIN16 R17, R17, R19
    MIN16 R20, R2, R3
    MAX16 R0, R0, R1
    ADD R1, R20, #7
    ADD R3, R17, #7
    ADD R21, R0, #-8
    AND R0, R21, #65520
    AND R2, R1, #65520
    AND R1, R18, #65520
    AND R3, R3, #65520
    MOV R19, #131072
    CMP.ltu R1, R1, R3
    CMP.ltu R0, R0, R2
    OR R0, R0, R1
    MOV R3, #-2147450881
    BNZ R0, L3, L3
    AND R2, R20, #64512
    LD R23, [R8 + #4], @p
    SHR R0, R17, #6
    LD R19, [R11 + #131080], @s
    SHL R1, R18, #10
    AND R18, R1, #66060288
    LD.F F2, [R11 + #131078], @s
    ST.F [R11 + #131112], F2, @s
    LD R24, [R11 + #131076], @s
    LD.F F2, [R11 + #131084], @s
    AND R0, R0, #1008
    LD R17, [R13 + #2], @p
    LD R25, [R12 + #4], @p
    SHL R20, R21, #16
    LD R28, [R11 + #131082], @s
    LD R26, [R5 + #2], @p
    FCVTS F22, R28
    LD R1, [R12 + #2], @p
    SHR R27, R19, #16
    SHR R3, R24, #16
    BITS.F F4, R25
    ST.F [R11 + #131118], F2, @s
    AND R22, R20, #-67108864
    FCVTS F3, R1
    FRCP F2, F8
    ADD R21, R0, R2
    LD R20, [R13 + #4], @p
    SHR R0, R28, #16
    FCVTS F18, R3
    LD R3, [R5 + #4], @p
    FCVTS F5, R17
    LD R2, [R8 + #2], @p
    FCVTS F13, R24
    FMUL F7, F1, F2
    FMUL F6, F0, F2
    FMUL F16, F10, F2
    FCVTS F11, R0
    ST.F [R11 + #131072], F3, @s
    FCVTS F17, R27
    FRCP F15, F9
    FMUL F12, F1, F15
    OR R0, R23, R25
    FMUL F28, F16, F13
    FMUL F19, F19, F2
    BITS.F F24, R20
    FCVTS F0, R2
    FSUB F1, F0, F3
    FMUL F14, F14, F15
    FMUL F21, F20, F15
    FMUL F2, F7, F1
    FSUB F0, F5, F3
    FMUL F20, F19, F0
    FMUL F27, F12, F22
    FMUL F5, F6, F0
    FMUL F26, F21, F0
    FCVTS F23, R19
    OR R0, R0, R20
    FSUB F5, F2, F5
    FMUL F1, F16, F1
    FMUL F15, F10, F15
    FCVTS F2, R26
    OR R28, R0, R3
    SHR R0, R28, #31
    MOV R19, R11
    FMUL F0, F14, F0
    FSUB F1, F20, F1
    FSUB F2, F2, F3
    FMUL F25, F15, F2
    FMUL F2, F12, F2
    FSUB F0, F0, F2
    XOR R24, R0, #1
    FMUL F20, F6, F23
    FMUL F10, F7, F13
    ST.F [R11 + #131076], F1, @s
    ST.F [R11 + #131108], F0, @s
    FMUL F1, F19, F23
    FMUL F13, F7, F18
    FMUL F0, F14, F23
    AND R27, R23, R25
    ST.F [R11 + #131106], F3, @s
    FSUB F2, F1, F28
    FSUB F3, F0, F27
    MIN16 R25, R1, R2
    FSUB F0, F25, F26
    FSUB F1, F10, F20
    FSUB F20, F24, F4
    AND R0, R28, #2147483647
    ST.F [R11 + #131080], F1, @s
    FMUL F10, F21, F17
    CMP.eq R1, R0, #0
    BITS.F F1, R3
    ST.F [R11 + #131082], F2, @s
    AND R0, R27, R20
    ST.F [R11 + #131110], F0, @s
    FMUL F0, F15, F22
    FMUL F2, F21, F23
    ST.F [R11 + #131114], F3, @s
    OR R20, R1, R24
    AND R0, R0, R3
    ADD R24, R11, #-30
    SHR R0, R0, #31
    FSUB F0, F0, F2
    XOR R1, R20, #-1
    AND R1, R0, R1
    FSUB F3, F1, F4
    ST.F [R11 + #131116], F0, @s
    ADD R2, R11, #42
    SHL R3, R1, #1
    OR R1, R0, R20
    FMUL F2, F16, F18
    FMUL F1, F19, F17
    ST.F [R11 + #131074], F5, @s
    MOV R0, R11
    CMOV R0, R1, R2
    BITS.F F0, R23
    FSUB F18, F1, F2
    FSUB F5, F0, F4
    FMUL F2, F6, F20
    ST.F [R0 + #131090], F4, @s
    FMUL F0, F14, F20
    FMUL F1, F7, F5
    FMUL F7, F12, F3
    ST.F [R11 + #131124], F4, @s
    FSUB F1, F1, F2
    FMUL F2, F6, F17
    ST.F [R0 + #131092], F1, @s
    FMUL F6, F21, F20
    FMUL F4, F19, F20
    MIN16 R0, R17, R26
    MIN16 R0, R25, R0
    CMOV R19, R1, R24
    ADD R17, R3, R20
    FMUL F3, F15, F3
    FMUL F1, F14, F17
    FMUL F5, F16, F5
    AND R20, F8, #-2147483648
    FSUB F7, F0, F7
    ADD R1, R21, R22
    FMUL F0, F15, F11
    ST.F [R11 + #131126], F7, @s
    FSUB F3, F3, F6
    FSUB F5, F4, F5
    FSUB F4, F13, F2
    FMUL F2, F12, F11
    ST.F [R11 + #131094], F5, @s
    ADD R2, R0, #65534
    ST.F [R11 + #131086], F4, @s
    ST.F [R11 + #131130], F3, @s
    ST.F [R11 + #131088], F18, @s
    FSUB F1, F1, F2
    FSUB F0, F0, F10
    ADD R3, R1, R18
    ST.F [R19 + #131120], F1, @s
    SHL R18, R0, #4
    ST.F [R19 + #131122], F0, @s
    SHL R1, R17, #18
    SHR R0, F9, #1
    ST [R11 + #131098], R7, @s
    AND R7, R18, #983040
    AND R2, R2, #65535
    ADD R3, R3, R7
    ADD R3, R3, R17
    ST [R11 + #131104], R14, @s
    XOR R3, R3, #524288
    AND R0, R0, #1073741824
    ADD R0, R20, R0
    ST [R11 + #131100], R6, @s
    ADD R0, R0, R2
    ADD R0, R0, R1
    ST [R11 + #131102], R4, @s
    ADD R19, R0, #65536
L3:
    JOIN
    SHR R2, F9, #31
    SHR R1, R15, #1
    SHR R0, F8, #31
    AND R18, R2, R1
    AND R17, R0, R1
    OR R0, R18, R17
    BZ R0, L13, L14
    LD R7, [R13 + #2], @p
    SHR R0, R19, #17
    LD R4, [R12 + #2], @p
    LD R6, [R8 + #2], @p
    SHR R2, R15, #2
    OR R1, R6, R4
    LD R14, [R5 + #2], @p
    OR R1, R1, R7
    OR R0, R0, R2
    OR R1, R1, R14
    SHR R1, R1, #16
    AND R0, R0, R1
    BZ R0, L12, L14
    LD R2, [R5 + #6], @p
    LD R13, [R13 + #6], @p
    LD R12, [R12 + #6], @p
    LD R22, [R8 + #6], @p
    MOV R20, R12
    MOV R8, R12
    CMOV R8, R17, R22
    CMOV R20, R18, R2
    MIN16 R1, R12, R8
    MIN16 R5, R13, R20
    MAX16 R0, R12, R8
    MIN16 R17, R1, R5
    FCVTS F6, R2
    SHR R26, R20, #16
    MAX16 R1, R13, R20
    SHR R21, R12, #16
    SHR R5, R13, #16
    FCVTS F5, R12
    SHR R24, R22, #16
    MAX16 R1, R0, R1
    SHR R0, R8, #16
    ADD R25, R1, #-8
    MIN16 R23, R21, R0
    MAX16 R0, R21, R0
    MAX16 R1, R5, R26
    SHR R18, R2, #16
    MAX16 R0, R0, R1
    MIN16 R1, R5, R26
    FCVTS F1, R24
    ADD R2, R17, #7
    MIN16 R1, R23, R1
    ADD R24, R0, #-8
    ADD R0, R1, #7
    FCVTS F0, R22
    AND R22, R1, #64512
    SHR R17, R17, #6
    SHL R23, R25, #10
    AND R26, R24, #65520
    AND R0, R0, #65520
    SHL R24, R24, #16
    AND R1, R25, #65520
    AND R2, R2, #65520
    FCVTS F2, R5
    CMP.ltu R0, R26, R0
    CMP.ltu R1, R1, R2
    FCVTS F3, R13
    FSUB F10, F3, F5
    FCVTS F4, R21
    OR R0, R0, R1
    FCVTS F3, R18
    FSUB F11, F6, F5
    FSUB F1, F1, F4
    FSUB F0, F0, F5
    FSUB F3, F3, F4
    FSUB F2, F2, F4
    AND R18, R23, #66060288
    AND R5, R17, #1008
    FMUL F6, F0, F2
    FMUL F5, F11, F2
    FMUL F4, F10, F3
    FMUL F7, F10, F1
    AND R21, R24, #-67108864
    FSUB F12, F6, F7
    FSUB F13, F4, F5
    BZ R0, L7, L14
    MOV R0, #-2147450881
    BR L14
L7:
    SHR R17, R19, #16
    BZ R17, L9, L9
    LDK R1, #17
    SHL R0, R16, #6
    ADD R9, R0, R1
L9:
    JOIN
    FRCP F7, F13
    FCVTS F18, R7
    FCVTS F17, R4
    ST [R9 + #30], R13, @g
    MOV.F F5, #48.0
    FCVTS F4, R14
    FCVTS F14, R6
    FRCP F9, F12
    FADD F15, F17, F5
    FSUB F16, F4, F17
    MIN16 R2, R7, R14
    FMUL F5, F2, F9
    FMUL F8, F3, F7
    FMUL F4, F0, F9
    FMUL F6, F2, F7
    ST [R9 + #22], R12, @g
    FSUB F3, F18, F17
    FSUB F2, F14, F17
    FMUL F1, F1, F9
    FMUL F5, F5, F2
    FMUL F0, F8, F3
    FMUL F8, F1, F3
    FMUL F1, F10, F9
    MIN16 R0, R4, R6
    ST [R9 + #28], R8, @g
    FSUB F5, F5, F8
    AND R1, F5, #-65536
    FMUL F5, F1, F2
    FMUL F1, F10, F7
    FMUL F2, F11, F7
    FMUL F4, F4, F3
    FMUL F6, F6, F16
    FSUB F0, F0, F6
    FSUB F4, F4, F5
    MIN16 R0, R0, R2
    ST.F [R9 + #16], F15, @g
    SHR R2, F4, #16
    FMUL F1, F1, F16
    FMUL F2, F2, F3
    ADD R1, R1, R2
    FSUB F1, F1, F2
    SHR R2, F1, #16
    ST [R9 + #18], R1, @g
    AND R1, F0, #-65536
    ADD R4, R1, R2
    SHL R1, R0, #4
    ADD R1, R1, #768
    SHR R2, F13, #1
    AND R2, R2, #1073741824
    AND R1, R1, #983040
    ADD R1, R22, R1
    ADD R0, R0, #46
    ADD R1, R1, R5
    ST [R9 + #26], R20, @g
    AND R5, F12, #-2147483648
    AND R0, R0, #65535
    ADD R1, R1, R21
    ADD R0, R0, R5
    ADD R1, R1, R18
    ST [R9 + #20], R4, @g
    ADD R0, R0, R2
    XOR R2, R1, #524291
    ADD R1, R0, #851968
    BZ R17, L11, L14
    ST [R9 + #24], R1, @g
    MOV R0, R2
    BR L14
L11:
    MOV R0, #-2147450881
    MOV R19, R1
    MOV R3, R2
    BR L14
L12:
    MOV R0, #-2147450881
    BR L14
L13:
    MOV R0, #-2147450881
L14:
    JOIN
    ST [R11 + #131128], R19, @s
    LDK R4, #16
    SHR R1, R15, #2
    ST [R11 + #131096], R19, @s
    SHL R2, R10, #1
    ADD R2, R2, R4
    ST [R2], R3, @g
    BZ R1, L16, L16
    LDK R2, #20
    SHL R1, R16, #1
    ADD R1, R1, R2
    ST [R1], R0, @g
L16:
    JOIN
    EXIT
