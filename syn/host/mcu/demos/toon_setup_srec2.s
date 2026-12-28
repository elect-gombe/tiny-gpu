; toon.cpp with SREC=2: a pair of triangles and its outline
; SHC_SEED=4 python3 tools/shc/shc.py shaders/toon.cpp -D SREC=2 -f toon_setup -o syn/host/mcu/demos/toon_setup_srec2.s
    SHL R0, R29, #2
    ADD R10, R0, R31
    SHL R11, R10, #6
    LD R1, [R11 + #131072], @s
    LD R0, [R11 + #131074], @s
    AND R12, R1, #65535
    AND R13, R0, #65535
    SHR R9, R1, #16
    LD R8, [R12], @p
    LD R14, [R13], @p
    SHR R7, R0, #16
    SHR R20, R8, #16
    LD R6, [R7], @p
    ADD R15, R11, #131072
    LD R5, [R9], @p
    SHR R3, R14, #16
    FCVTS F5, R20
    FCVTS F6, R8
    FCVTS F1, R14
    FCVTS F3, R3
    SHR R1, R5, #16
    FCVTS F0, R5
    SHR R0, R6, #16
    FCVTS F2, R1
    FCVTS F4, R0
    FSUB F14, F1, F6
    FCVTS F1, R6
    FSUB F2, F2, F5
    FSUB F4, F4, F5
    FSUB F1, F1, F6
    FSUB F0, F0, F6
    FSUB F3, F3, F5
    FMUL F5, F0, F3
    FMUL F6, F14, F2
    FMUL F8, F1, F3
    FMUL F7, F14, F4
    LD R17, [R11 + #131086], @s
    FSUB F7, F7, F8
    FSUB F8, F5, F6
    MOV R16, #-2147450881
    CMPF.le R1, F7, #0.0
    CMPF.le R0, F8, #0.0
    SHR R4, R17, #3
    MUL R2, R1, R17
    MUL R1, R0, R17
    MOV R18, #131072
    AND R0, R1, R2
    BNZ R0, L3, L3
    CMOV R5, R1, R8
    CMOV R6, R2, R8
    MAX16 R19, R8, R5
    MIN16 R0, R8, R5
    MAX16 R22, R14, R6
    SHR R18, R6, #16
    SHR R1, R5, #16
    MOV R16, #-2147450881
    MIN16 R2, R14, R6
    MIN16 R21, R3, R18
    MAX16 R22, R19, R22
    MAX16 R3, R3, R18
    MOV R18, #131072
    MIN16 R19, R20, R1
    MIN16 R21, R19, R21
    MAX16 R1, R20, R1
    MIN16 R19, R0, R2
    ADD R0, R21, #7
    ADD R2, R19, #7
    ADD R20, R22, #-8
    MAX16 R1, R1, R3
    AND R3, R2, #65520
    ADD R22, R1, #-8
    AND R2, R0, #65520
    AND R1, R20, #65520
    AND R0, R22, #65520
    CMP.ltu R1, R1, R3
    CMP.ltu R0, R0, R2
    OR R0, R0, R1
    BNZ R0, L3, L3
    LD.F F6, [R11 + #131078], @s
    LD R16, [R9 + #2], @p
    SHR R0, R19, #6
    LD R19, [R11 + #131080], @s
    AND R21, R21, #64512
    AND R3, R0, #1008
    MOV R18, R11
    LD.F F5, [R11 + #131084], @s
    LD R2, [R11 + #131076], @s
    FRCP F15, F8
    LD R23, [R11 + #131082], @s
    LD R24, [R12 + #2], @p
    FCVTS F9, R2
    LD R1, [R12 + #4], @p
    LD R0, [R13 + #2], @p
    FRCP F13, F7
    ADD R21, R3, R21
    ST.F [R11 + #131112], F6, @s
    FMUL F12, F2, F15
    LD R3, [R7 + #4], @p
    FCVTS F11, R23
    FMUL F6, F4, F13
    FMUL F10, F1, F13
    FMUL F20, F14, F13
    FCVTS F2, R24
    FMUL F19, F0, F15
    SHR R28, R19, #16
    FCVTS F1, R16
    FCVTS F4, R0
    SHR R26, R2, #16
    FCVTS F22, R19
    LD R2, [R7 + #2], @p
    FMUL F14, F14, F15
    FMUL F16, F3, F15
    FCVTS F0, R2
    FSUB F17, F4, F2
    FMUL F18, F3, F13
    FSUB F1, F1, F2
    ST.F [R11 + #131072], F2, @s
    ST.F [R11 + #131106], F2, @s
    SHR R25, R23, #16
    FMUL F13, F19, F17
    FMUL F15, F14, F1
    FSUB F0, F0, F2
    FMUL F4, F18, F0
    LD R27, [R9 + #4], @p
    ADD R23, R11, #-30
    FMUL F1, F16, F1
    FMUL F3, F12, F17
    FMUL F25, F14, F9
    FMUL F2, F10, F17
    BITS.F F21, R3
    ST.F [R11 + #131118], F5, @s
    FSUB F1, F1, F3
    ST.F [R11 + #131074], F1, @s
    FMUL F1, F20, F0
    FMUL F0, F16, F9
    FMUL F3, F6, F17
    SHL R19, R20, #10
    FSUB F23, F3, F4
    FSUB F1, F1, F2
    AND R19, R19, #66060288
    FSUB F3, F13, F15
    BITS.F F17, R1
    FMUL F2, F12, F22
    ST.F [R11 + #131110], F1, @s
    FMUL F1, F19, F22
    ST.F [R11 + #131076], F3, @s
    BITS.F F24, R27
    FCVTS F13, R28
    FCVTS F5, R25
    OR R28, R27, R1
    FSUB F3, F0, F2
    ADD R25, R11, #42
    FMUL F0, F6, F22
    FCVTS F15, R26
    LD R26, [R13 + #4], @p
    SHL R20, R22, #16
    FMUL F9, F20, F5
    FSUB F2, F1, F25
    FMUL F1, F20, F11
    OR R22, R28, R26
    FMUL F4, F18, F11
    FSUB F4, F0, F4
    OR R22, R22, R3
    MIN16 R2, R0, R2
    AND R0, R22, #2147483647
    AND R27, R27, R1
    BITS.F F0, R26
    FMUL F11, F18, F5
    CMP.lt R1, R22, #0
    ST.F [R11 + #131080], F3, @s
    ST.F [R11 + #131082], F2, @s
    CMP.eq R22, R0, #0
    MIN16 R16, R24, R16
    FMUL F3, F10, F22
    AND R0, R27, R26
    ST.F [R11 + #131108], F23, @s
    MIN16 R16, R16, R2
    XOR R1, R1, #1
    FSUB F2, F24, F17
    AND R0, R0, R3
    OR R2, R1, R22
    SHR R0, R0, #31
    SHL R26, R16, #4
    ST.F [R11 + #131114], F4, @s
    FSUB F1, F1, F3
    OR R22, R0, R2
    XOR R1, R2, #-1
    ST.F [R11 + #131116], F1, @s
    AND R3, F8, #-2147483648
    FSUB F1, F21, F17
    AND R24, R20, #-67108864
    MOV R20, R11
    CMOV R18, R22, R25
    AND R0, R0, R1
    SHL R0, R0, #1
    FSUB F22, F0, F17
    CMOV R20, R22, R23
    FMUL F21, F19, F22
    ST.F [R18 + #131090], F17, @s
    ADD R22, R0, R2
    FMUL F0, F16, F2
    ST.F [R11 + #131124], F17, @s
    FMUL F17, F14, F2
    FMUL F3, F20, F1
    FMUL F19, F19, F13
    FMUL F2, F12, F22
    FSUB F2, F0, F2
    FMUL F0, F6, F22
    FMUL F1, F18, F1
    FMUL F4, F16, F15
    ST.F [R18 + #131092], F2, @s
    FSUB F0, F0, F1
    ST.F [R11 + #131126], F0, @s
    FMUL F5, F12, F13
    FMUL F2, F14, F15
    FMUL F0, F10, F13
    FMUL F1, F6, F13
    FMUL F6, F10, F22
    FSUB F6, F3, F6
    FSUB F3, F21, F17
    AND R2, R26, #983040
    ST.F [R11 + #131130], F6, @s
    FSUB F4, F4, F5
    SHL R18, R22, #18
    FSUB F2, F19, F2
    ADD R1, R21, R24
    ST.F [R11 + #131086], F4, @s
    ST.F [R11 + #131094], F3, @s
    SHR R0, F7, #1
    ST.F [R11 + #131088], F2, @s
    FSUB F1, F1, F11
    FSUB F0, F9, F0
    ST.F [R20 + #131120], F1, @s
    ST.F [R20 + #131122], F0, @s
    ADD R1, R1, R19
    ST [R11 + #131100], R5, @s
    AND R0, R0, #1073741824
    ADD R2, R1, R2
    ST [R11 + #131098], R8, @s
    ADD R1, R16, #65534
    ADD R2, R2, R22
    AND R1, R1, #65535
    ADD R0, R3, R0
    XOR R16, R2, #524288
    ADD R0, R0, R1
    ADD R0, R0, R18
    ST [R11 + #131102], R14, @s
    ADD R18, R0, #65536
    ST [R11 + #131104], R6, @s
L3:
    JOIN
    SHR R1, R17, #1
    SHR R2, F8, #31
    SHR R0, F7, #31
    AND R14, R2, R1
    AND R20, R0, R1
    OR R0, R20, R14
    BZ R0, L13, L14
    LD R5, [R9 + #2], @p
    LD R3, [R12 + #2], @p
    SHR R0, R18, #17
    SHR R1, R17, #2
    OR R0, R0, R1
    LD R6, [R13 + #2], @p
    OR R1, R5, R3
    LD R8, [R7 + #2], @p
    OR R1, R1, R6
    OR R1, R1, R8
    SHR R1, R1, #16
    AND R0, R0, R1
    BZ R0, L12, L14
    LD R13, [R13 + #6], @p
    LD R19, [R12 + #6], @p
    LD R2, [R7 + #6], @p
    SHR R22, R19, #16
    LD R9, [R9 + #6], @p
    MOV R21, R19
    FCVTS F7, R22
    CMOV R21, R20, R2
    MOV R20, R19
    MAX16 R26, R13, R21
    SHR R12, R21, #16
    CMOV R20, R14, R9
    MIN16 R0, R19, R20
    FCVTS F2, R2
    SHR R23, R13, #16
    SHR R7, R9, #16
    MIN16 R14, R13, R21
    MIN16 R24, R23, R12
    SHR R25, R20, #16
    MAX16 R1, R19, R20
    MIN16 R14, R0, R14
    MIN16 R0, R22, R25
    MAX16 R1, R1, R26
    ADD R26, R1, #-8
    MIN16 R24, R0, R24
    MAX16 R0, R22, R25
    AND R22, R26, #65520
    ADD R27, R24, #7
    MAX16 R1, R23, R12
    FCVTS F0, R13
    MAX16 R0, R0, R1
    ADD R12, R14, #7
    FCVTS F1, R19
    FCVTS F4, R23
    ADD R1, R0, #-8
    FCVTS F3, R9
    SHR R0, R14, #6
    SHL R23, R1, #16
    FSUB F4, F4, F7
    FSUB F14, F3, F1
    AND R14, R1, #65520
    SHR R9, R2, #16
    AND R24, R24, #64512
    AND R25, R0, #1008
    AND R0, R27, #65520
    SHL R2, R26, #10
    FCVTS F3, R7
    AND R1, R12, #65520
    AND R2, R2, #66060288
    CMP.ltu R1, R22, R1
    FSUB F3, F3, F7
    FSUB F2, F2, F1
    CMP.ltu R0, R14, R0
    FCVTS F5, R9
    FSUB F1, F0, F1
    FMUL F0, F14, F4
    FMUL F6, F1, F3
    FMUL F8, F2, F4
    FSUB F5, F5, F7
    FMUL F7, F1, F5
    AND R9, R23, #-67108864
    OR R0, R0, R1
    FSUB F12, F7, F8
    FSUB F0, F0, F6
    BZ R0, L7, L14
    MOV R0, #-2147450881
    BR L14
L7:
    SHR R7, R18, #16
    BZ R7, L9, L9
    LDK R0, #17
    SHL R1, R4, #6
    ADD R15, R0, R1
L9:
    JOIN
    FRCP F11, F0
    ST [R15 + #30], R13, @g
    FMUL F6, F4, F11
    FCVTS F10, R5
    FRCP F13, F12
    MIN16 R0, R3, R5
    MOV.F F7, #48.0
    FCVTS F15, R3
    FCVTS F9, R6
    FMUL F16, F4, F13
    FMUL F2, F2, F13
    FMUL F8, F5, F13
    FADD F7, F15, F7
    FSUB F10, F10, F15
    FMUL F4, F1, F11
    ST [R15 + #28], R20, @g
    FMUL F3, F3, F11
    FSUB F9, F9, F15
    ST [R15 + #26], R21, @g
    FMUL F11, F14, F11
    FMUL F4, F4, F10
    FMUL F5, F1, F13
    FMUL F2, F2, F9
    FMUL F1, F11, F9
    AND R12, F0, #-2147483648
    FSUB F4, F1, F4
    FCVTS F0, R8
    FMUL F1, F6, F10
    FMUL F3, F3, F9
    FSUB F6, F1, F3
    FSUB F0, F0, F15
    FMUL F3, F16, F0
    FMUL F1, F8, F9
    MIN16 R1, R6, R8
    ST.F [R15 + #16], F7, @g
    MIN16 R0, R0, R1
    ADD R1, R0, #46
    AND R3, F6, #-65536
    FMUL F0, F5, F0
    SHR R5, F4, #16
    ADD R3, R3, R5
    FSUB F1, F1, F3
    FSUB F0, F0, F2
    ST [R15 + #18], R3, @g
    SHL R0, R0, #4
    AND R3, F1, #-65536
    ADD R0, R0, #768
    SHR R5, F0, #16
    AND R0, R0, #983040
    ADD R5, R3, R5
    SHR R3, F12, #1
    ADD R0, R24, R0
    ADD R0, R0, R25
    AND R1, R1, #65535
    ST [R15 + #20], R5, @g
    AND R3, R3, #1073741824
    ADD R0, R0, R9
    ADD R0, R0, R2
    ADD R1, R1, R12
    ADD R1, R1, R3
    ADD R2, R1, #851968
    ST [R15 + #22], R19, @g
    XOR R1, R0, #524291
    BZ R7, L11, L14
    ST [R15 + #24], R2, @g
    MOV R0, R1
    BR L14
L11:
    MOV R0, #-2147450881
    MOV R18, R2
    MOV R16, R1
    BR L14
L12:
    MOV R0, #-2147450881
    BR L14
L13:
    MOV R0, #-2147450881
L14:
    JOIN
    ST [R11 + #131128], R18, @s
    LDK R1, #16
    ST [R11 + #131096], R18, @s
    SHL R2, R10, #1
    ADD R2, R1, R2
    SHR R1, R17, #2
    ST [R2], R16, @g
    BZ R1, L16, L16
    LDK R1, #20
    SHL R2, R4, #1
    ADD R1, R1, R2
    ST [R1], R0, @g
L16:
    JOIN
    EXIT
