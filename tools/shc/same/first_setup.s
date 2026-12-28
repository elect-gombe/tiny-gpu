; toon.cpp: the setup program. Written by toon_setup.py, which says what it does
    MUL R0, R29, #4
    ADD R0, R0, R31
    AND R1, R0, #127
    SHL R1, R1, #6
    ADD R1, R1, #131072
    MOV R2, #0
    FCVTU F0, R2
    MOV R3, #2147516415
    MOV R4, #2147516415
    MOV R5, #0
    LD R6, [R1], @g
    LD R7, [R1 + #2], @g
    AND R8, R6, #65535
    SHR R6, R6, #16
    AND R9, R7, #65535
    SHR R7, R7, #16
    LD R10, [R8], @g
    LD R11, [R6], @g
    LD R12, [R9], @g
    LD R13, [R7], @g
    LD R14, [R1 + #36], @g
    LD R15, [R1 + #38], @g
    FCVTS F1, R10
    SHR R16, R10, #16
    FCVTS F2, R16
    FCVTS F3, R11
    SHR R17, R11, #16
    FCVTS F4, R17
    FCVTS F5, R12
    SHR R17, R12, #16
    FCVTS F6, R17
    FCVTS F7, R13
    SHR R18, R13, #16
    FCVTS F8, R18
    FSUB F3, F3, F1
    FSUB F4, F4, F2
    FSUB F5, F5, F1
    FSUB F6, F6, F2
    FSUB F7, F7, F1
    FSUB F8, F8, F2
    FMUL F1, F3, F6
    FMUL F2, F4, F5
    FSUB F1, F1, F2
    FMUL F2, F5, F8
    FMUL F9, F6, F7
    FSUB F2, F2, F9
    CMPF.lt R18, F0, F1
    CMPF.lt R19, F0, F2
    CMPF.lt R20, F1, F0
    CMPF.lt R21, F2, F0
    AND R22, R20, R14
    AND R23, R21, R14
    OR R18, R18, R22
    OR R19, R19, R23
    SHR R14, R14, #1
    AND R20, R20, R14
    AND R21, R21, R14
    OR R14, R18, R19
    BZ R14, NB, NB
    MOV R14, R10
    CMOV R14, R18, R11
    MOV R11, R10
    CMOV R11, R19, R13
    SHR R13, R14, #16
    SHR R18, R11, #16
    MIN16 R19, R10, R14
    MIN16 R19, R19, R12
    MIN16 R19, R19, R11
    MIN16 R24, R16, R13
    MIN16 R24, R24, R17
    MIN16 R24, R24, R18
    MAX16 R25, R10, R14
    MAX16 R25, R25, R12
    MAX16 R25, R25, R11
    MAX16 R13, R16, R13
    MAX16 R13, R13, R17
    MAX16 R13, R13, R18
    SUB R25, R25, #8
    SUB R13, R13, #8
    ADD R16, R19, #7
    AND R16, R16, #65520
    AND R17, R25, #65520
    CMP.lt R17, R17, R16
    ADD R16, R24, #7
    AND R16, R16, #65520
    AND R18, R13, #65520
    CMP.lt R18, R18, R16
    OR R16, R17, R18
    AND R19, R19, #64512
    SHR R19, R19, #6
    AND R17, R24, #64512
    OR R17, R17, R19
    AND R25, R25, #64512
    SHL R25, R25, #10
    OR R17, R17, R25
    AND R13, R13, #64512
    SHL R13, R13, #16
    OR R17, R17, R13
    BNZ R16, NB1, NB1
    MOV R5, #1
    MOV R3, R17
    LD R13, [R8 + #2], @g
    LD R16, [R6 + #2], @g
    LD R17, [R9 + #2], @g
    LD R18, [R7 + #2], @g
    LD F9, [R1 + #4], @g
    LD F10, [R1 + #8], @g
    LD F11, [R1 + #10], @g
    LD F12, [R1 + #14], @g
    LD F13, [R1 + #32], @g
    LD F14, [R1 + #34], @g
    LD F15, [R8 + #4], @g
    LD F16, [R6 + #4], @g
    LD F17, [R9 + #4], @g
    LD F18, [R7 + #4], @g
    FCVTS F19, R13
    FCVTS F20, R16
    FCVTS F21, R17
    FCVTS F22, R18
    FSUB F20, F20, F19
    FSUB F16, F16, F15
    FSUB F21, F21, F19
    FSUB F17, F17, F15
    FSUB F22, F22, F19
    FSUB F18, F18, F15
    FRCP F1, F1
    FRCP F2, F2
    FMUL F23, F6, F1
    FMUL F4, F4, F1
    FMUL F3, F3, F1
    FMUL F1, F5, F1
    FMUL F8, F8, F2
    FMUL F6, F6, F2
    FMUL F5, F5, F2
    FMUL F2, F7, F2
    ST [R1 + #0], F19, @g
    FMUL F7, F20, F23
    FMUL F24, F21, F4
    FSUB F7, F7, F24
    ST [R1 + #2], F7, @g
    FMUL F7, F21, F3
    FMUL F24, F20, F1
    FSUB F7, F7, F24
    ST [R1 + #4], F7, @g
    ST [R1 + #34], F19, @g
    FMUL F7, F21, F8
    FMUL F24, F22, F6
    FSUB F7, F7, F24
    ST [R1 + #36], F7, @g
    FMUL F7, F22, F5
    FMUL F24, F21, F2
    FSUB F7, F7, F24
    ST [R1 + #38], F7, @g
    FMUL F7, F9, F23
    FMUL F24, F11, F4
    FSUB F7, F7, F24
    ST [R1 + #8], F7, @g
    FMUL F7, F11, F3
    FMUL F24, F9, F1
    FSUB F7, F7, F24
    ST [R1 + #10], F7, @g
    FMUL F7, F11, F8
    FMUL F24, F13, F6
    FSUB F7, F7, F24
    ST [R1 + #42], F7, @g
    FMUL F7, F13, F5
    FMUL F24, F11, F2
    FSUB F7, F7, F24
    ST [R1 + #44], F7, @g
    FMUL F7, F10, F23
    FMUL F24, F12, F4
    FSUB F7, F7, F24
    ST [R1 + #14], F7, @g
    FMUL F7, F12, F3
    FMUL F24, F10, F1
    FSUB F7, F7, F24
    ST [R1 + #16], F7, @g
    FMUL F7, F12, F8
    FMUL F24, F14, F6
    FSUB F7, F7, F24
    ST [R1 + #48], F7, @g
    FMUL F7, F14, F5
    FMUL F24, F12, F2
    FSUB F7, F7, F24
    ST [R1 + #50], F7, @g
    ST [R1 + #18], F15, @g
    FMUL F7, F16, F23
    FMUL F24, F17, F4
    FSUB F7, F7, F24
    ST [R1 + #20], F7, @g
    FMUL F7, F17, F3
    FMUL F24, F16, F1
    FSUB F7, F7, F24
    ST [R1 + #22], F7, @g
    ST [R1 + #52], F15, @g
    FMUL F7, F17, F8
    FMUL F24, F18, F6
    FSUB F7, F7, F24
    ST [R1 + #54], F7, @g
    FMUL F7, F18, F5
    FMUL F24, F17, F2
    FSUB F7, F7, F24
    ST [R1 + #58], F7, @g
    ST [R1 + #26], R10, @g
    ST [R1 + #28], R14, @g
    ST [R1 + #30], R12, @g
    ST [R1 + #32], R11, @g
    MIN16 R10, R13, R16
    MIN16 R10, R10, R17
    MIN16 R10, R10, R18
    XOR R11, R10, #32768
    SHL R11, R11, #4
    AND R11, R11, #983040
    OR R3, R3, R11
    SUB R10, R10, #2
    AND R10, R10, #65535
    SHL R11, R22, #31
    OR R10, R10, R11
    AND R11, R23, #1
    SHL R11, R11, #30
    OR R10, R10, R11
    OR R10, R10, #65536
    MOV R12, #65536
    MOV R13, R1
    ST [R13 + #56], R12, @g
    ST [R13 + #24], R10, @g
NB1:
    JOIN
NB:
    JOIN
    OR R10, R20, R21
    BZ R10, NO, NO
    LD R10, [R8 + #2], @g
    LD R12, [R6 + #2], @g
    LD R13, [R9 + #2], @g
    LD R14, [R7 + #2], @g
    MOV R16, #1
    CMP.ltu R17, R2, R15
    CMOV R16, R5, R17
    OR R18, R10, R12
    OR R18, R18, R13
    OR R18, R18, R14
    SHR R18, R18, #16
    AND R18, R18, R16
    BZ R18, NO2, NO2
    LD R8, [R8 + #6], @g
    LD R6, [R6 + #6], @g
    LD R9, [R9 + #6], @g
    LD R7, [R7 + #6], @g
    MOV R16, R8
    CMOV R16, R20, R6
    MOV R18, R8
    CMOV R18, R21, R7
    FCVTS F1, R8
    SHR R19, R8, #16
    FCVTS F2, R19
    FCVTS F3, R6
    SHR R6, R6, #16
    FCVTS F4, R6
    FCVTS F5, R9
    SHR R6, R9, #16
    FCVTS F6, R6
    FCVTS F7, R7
    SHR R7, R7, #16
    FCVTS F8, R7
    FSUB F3, F3, F1
    FSUB F4, F4, F2
    FSUB F5, F5, F1
    FSUB F6, F6, F2
    FSUB F7, F7, F1
    FSUB F8, F8, F2
    FMUL F1, F3, F6
    FMUL F2, F4, F5
    FSUB F1, F1, F2
    FMUL F2, F5, F8
    FMUL F9, F6, F7
    FSUB F2, F2, F9
    SHR R7, R16, #16
    SHR R22, R18, #16
    MIN16 R23, R8, R16
    MIN16 R23, R23, R9
    MIN16 R23, R23, R18
    MIN16 R24, R19, R7
    MIN16 R24, R24, R6
    MIN16 R24, R24, R22
    MAX16 R25, R8, R16
    MAX16 R25, R25, R9
    MAX16 R25, R25, R18
    MAX16 R7, R19, R7
    MAX16 R7, R7, R6
    MAX16 R7, R7, R22
    SUB R25, R25, #8
    SUB R7, R7, #8
    ADD R6, R23, #7
    AND R6, R6, #65520
    AND R19, R25, #65520
    CMP.lt R19, R19, R6
    ADD R6, R24, #7
    AND R6, R6, #65520
    AND R22, R7, #65520
    CMP.lt R22, R22, R6
    OR R6, R19, R22
    AND R23, R23, #64512
    SHR R23, R23, #6
    AND R19, R24, #64512
    OR R19, R19, R23
    AND R25, R25, #64512
    SHL R25, R25, #10
    OR R19, R19, R25
    AND R7, R7, #64512
    SHL R7, R7, #16
    OR R19, R19, R7
    BNZ R6, NO1, NO1
    CMPF.lt R6, F1, F0
    CMPF.lt R7, F2, F0
    AND R6, R6, R20
    AND R7, R7, R21
    SHL R20, R15, #6
    LDK R21, #17
    ADD R20, R20, R21
    MOV R21, R1
    CMOV R21, R5, R20
    ADD R10, R10, #48
    FCVTS F9, R10
    ADD R12, R12, #48
    FCVTS F10, R12
    ADD R13, R13, #48
    FCVTS F11, R13
    ADD R14, R14, #48
    FCVTS F12, R14
    FSUB F10, F10, F9
    FSUB F11, F11, F9
    FSUB F12, F12, F9
    FRCP F1, F1
    FRCP F2, F2
    FMUL F13, F6, F1
    FMUL F4, F4, F1
    FMUL F3, F3, F1
    FMUL F1, F5, F1
    FMUL F8, F8, F2
    FMUL F6, F6, F2
    FMUL F5, F5, F2
    FMUL F2, F7, F2
    ST [R21 + #0], F9, @g
    FMUL F7, F10, F13
    FMUL F4, F11, F4
    FSUB F7, F7, F4
    ST [R21 + #2], F7, @g
    FMUL F7, F11, F3
    FMUL F4, F10, F1
    FSUB F7, F7, F4
    ST [R21 + #4], F7, @g
    ST [R21 + #34], F9, @g
    FMUL F7, F11, F8
    FMUL F4, F12, F6
    FSUB F7, F7, F4
    ST [R21 + #36], F7, @g
    FMUL F7, F12, F5
    FMUL F4, F11, F2
    FSUB F7, F7, F4
    ST [R21 + #38], F7, @g
    MOV R20, #1
    FCVTU F1, R20
    FMA F2, F1, F0, #18
    FMA F3, F1, F0, #19
    ST [R21 + #6], F2, @g
    ST [R21 + #8], F0, @g
    ST [R21 + #10], F0, @g
    ST [R21 + #12], F3, @g
    ST [R21 + #14], F0, @g
    ST [R21 + #16], F0, @g
    ST [R21 + #18], F1, @g
    ST [R21 + #20], F0, @g
    ST [R21 + #22], F0, @g
    ST [R21 + #40], F2, @g
    ST [R21 + #42], F0, @g
    ST [R21 + #44], F0, @g
    ST [R21 + #46], F3, @g
    ST [R21 + #48], F0, @g
    ST [R21 + #50], F0, @g
    ST [R21 + #52], F1, @g
    ST [R21 + #54], F0, @g
    ST [R21 + #58], F0, @g
    ST [R21 + #26], R8, @g
    ST [R21 + #28], R16, @g
    ST [R21 + #30], R9, @g
    ST [R21 + #32], R18, @g
    MIN16 R8, R10, R12
    MIN16 R8, R8, R13
    MIN16 R8, R8, R14
    XOR R9, R8, #32768
    SHL R9, R9, #4
    AND R9, R9, #983040
    OR R19, R19, R9
    SUB R8, R8, #2
    AND R8, R8, #65535
    SHL R20, R6, #31
    OR R8, R8, R20
    AND R20, R7, #1
    SHL R20, R20, #30
    OR R8, R8, R20
    OR R8, R8, #65536
    MOV R6, #65536
    MOV R7, R21
    ST [R7 + #56], R6, @g
    ST [R7 + #24], R8, @g
    MOV R20, R5
    MOV R17, R19
    CMOV R17, R5, R4
    CMOV R4, R5, R19
    XOR R20, R5, #1
    CMOV R3, R20, R17
    MOV R5, #1
NO1:
    JOIN
NO2:
    JOIN
NO:
    JOIN
    BNZ R5, FR, FR
    MOV R11, #131072
    ST [R1 + #56], R11, @g
    ST [R1 + #24], R11, @g
FR:
    JOIN
    LDK R1, #16
    ADD R0, R0, R0
    ADD R0, R0, R1
    ST [R0], R3, @g
    CMP.ltu R11, R2, R15
    BZ R11, X, X
    ADD R0, R15, R15
    LDK R1, #20
    ADD R0, R0, R1
    ST [R0], R4, @g
X:
    JOIN
    EXIT
