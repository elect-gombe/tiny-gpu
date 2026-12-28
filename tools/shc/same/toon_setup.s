; toon.cpp: a pair of triangles and its outline (shaders/toon.cpp: toon_setup), made by tools/spv
; order STEP=3 LFP=5 LINT=4 LMEM=38 4=-28 5=-2 27=1 29=-1 36=4 37=-2 38=-16 40=3 41=-61 43=28 57=-2 58=-67 62=56 73=4 81=-1 89=-45 91=-1 94=-33 100=-4 113=6 115=2 118=-60 134=68 137=6 141=-2 158=-10 159=1 163=-21 174=3 176=-4 193=3 194=-22 198=1 206=-1 218=-25 219=20 227=33 228=12 232=4 234=38 237=-13 238=3 239=-2 241=-9 245=-3 248=97 255=9 264=-2 265=6 271=19 274=-4 276=-6 286=6 293=1 296=2 301=-2 307=-7 309=-4 311=-37 315=-34 321=-19 323=25 335=4 336=-3 340=2 346=-4 352=-17 353=-6 361=4 363=-4 364=2 367=3 368=-5 369=13 373=16 375=-95 380=-4 383=-18 386=-4 388=2 392=-13 395=-6 397=-51 409=6 414=-2
    MUL R0, R29, #4
    ADD R11, R0, R31
    SHL R0, R11, #6
    LD R2, [R0 + #131072], @g
    LD R1, [R0 + #131074], @g
    AND R10, R2, #65535
    SHR R9, R2, #16
    AND R12, R1, #65535
    SHR R5, R1, #16
    LD R6, [R10], @g
    LD R13, [R9], @g
    LD R7, [R12], @g
    LD R4, [R5], @g
    LD R8, [R0 + #131108], @g
    FCVTS F3, R6
    SHR R3, R6, #16
    FCVTS F2, R3
    FCVTS F0, R13
    SHR R1, R13, #16
    FCVTS F1, R1
    FCVTS F5, R7
    SHR R20, R7, #16
    FCVTS F4, R20
    FCVTS F7, R4
    SHR R1, R4, #16
    FCVTS F6, R1
    FSUB F7, F7, F3
    FSUB F9, F6, F2
    FSUB F8, F5, F3
    FSUB F22, F4, F2
    FSUB F0, F0, F3
    FSUB F1, F1, F2
    FMUL F2, F0, F22
    FMUL F3, F1, F8
    FSUB F5, F2, F3
    FMUL F2, F8, F9
    FMUL F3, F22, F7
    FSUB F6, F2, F3
    CMPF.le R1, F5, #0.0
    AND R1, R1, R8
    CMPF.le R2, F6, #0.0
    AND R2, R2, R8
    MOV R15, #-2147450881
    MOV R14, #131072
    LD R16, [R0 + #131110], @g
    AND R0, R1, R2
    BNZ R0, L3, L3
    CMOV R13, R1, R6
    CMOV R4, R2, R6
    SHR R0, R13, #16
    SHR R1, R4, #16
    MIN16 R2, R6, R13
    MIN16 R17, R7, R4
    MIN16 R17, R2, R17
    MAX16 R2, R6, R13
    MAX16 R18, R7, R4
    MAX16 R2, R2, R18
    ADD R18, R2, #-8
    MIN16 R2, R3, R0
    MIN16 R19, R20, R1
    MIN16 R19, R2, R19
    MAX16 R0, R3, R0
    MAX16 R1, R20, R1
    MAX16 R0, R0, R1
    ADD R1, R0, #-8
    AND R0, R18, #65520
    ADD R2, R17, #7
    AND R2, R2, #65520
    CMP.ltu R0, R0, R2
    AND R2, R1, #65520
    ADD R3, R19, #7
    AND R3, R3, #65520
    CMP.ltu R2, R2, R3
    OR R0, R0, R2
    BNZ R0, L3, L3
    SHL R0, R1, #16
    AND R20, R0, #-67108864
    SHL R0, R18, #10
    AND R1, R0, #66060288
    AND R3, R19, #64512
    SHR R0, R17, #6
    AND R14, R0, #1008
    LD R0, [R10 + #2], @g
    LD R17, [R9 + #2], @g
    LD R2, [R12 + #2], @g
    LD R15, [R5 + #2], @g
    SHL R18, R11, #6
    LD.F F21, [R18 + #131076], @g
    LD.F F18, [R18 + #131080], @g
    LD.F F19, [R18 + #131082], @g
    LD.F F16, [R18 + #131086], @g
    LD.F F20, [R18 + #131104], @g
    LD.F F17, [R18 + #131106], @g
    LD R19, [R10 + #4], @g
    BITS.F F2, R19
    FCVTS F24, R0
    LD.F F3, [R9 + #4], @g
    FCVTS F23, R17
    LD.F F15, [R12 + #4], @g
    FCVTS F26, R2
    LD.F F14, [R5 + #4], @g
    FCVTS F25, R15
    FRCP F10, F5
    FMUL F4, F10, F22
    FMUL F13, F10, F1
    FMUL F12, F10, F0
    FMUL F11, F10, F8
    FRCP F0, F6
    FMUL F10, F0, F9
    FMUL F9, F0, F22
    FMUL F8, F0, F8
    FMUL F7, F0, F7
    FSUB F1, F23, F24
    FSUB F23, F26, F24
    FSUB F22, F25, F24
    ST.F [R18 + #131072], F24, @g
    FMUL F0, F1, F4
    FMUL F25, F23, F13
    FSUB F0, F0, F25
    ST.F [R18 + #131074], F0, @g
    FMUL F0, F23, F12
    FMUL F1, F1, F11
    FSUB F0, F0, F1
    ST.F [R18 + #131076], F0, @g
    ST.F [R18 + #131106], F24, @g
    FMUL F0, F23, F10
    FMUL F1, F22, F9
    FSUB F0, F0, F1
    ST.F [R18 + #131108], F0, @g
    FMUL F0, F22, F8
    FMUL F1, F23, F7
    FSUB F0, F0, F1
    ST.F [R18 + #131110], F0, @g
    FMUL F0, F21, F4
    FMUL F1, F19, F13
    FSUB F0, F0, F1
    ST.F [R18 + #131080], F0, @g
    FMUL F0, F19, F12
    FMUL F1, F21, F11
    FSUB F0, F0, F1
    ST.F [R18 + #131082], F0, @g
    FMUL F0, F19, F10
    FMUL F1, F20, F9
    FSUB F0, F0, F1
    ST.F [R18 + #131114], F0, @g
    FMUL F0, F20, F8
    FMUL F1, F19, F7
    FSUB F0, F0, F1
    ST.F [R18 + #131116], F0, @g
    FMUL F0, F18, F4
    FMUL F1, F16, F13
    FSUB F0, F0, F1
    ST.F [R18 + #131086], F0, @g
    FMUL F0, F16, F12
    FMUL F1, F18, F11
    FSUB F0, F0, F1
    ST.F [R18 + #131088], F0, @g
    FMUL F0, F16, F10
    FMUL F1, F17, F9
    FSUB F0, F0, F1
    ST.F [R18 + #131120], F0, @g
    FMUL F0, F17, F8
    FMUL F1, F16, F7
    FSUB F0, F0, F1
    ST.F [R18 + #131122], F0, @g
    FSUB F3, F3, F2
    FSUB F1, F15, F2
    FSUB F0, F14, F2
    ST [R18 + #131090], R19, @g
    FMUL F2, F3, F4
    FMUL F4, F1, F13
    FSUB F2, F2, F4
    ST.F [R18 + #131092], F2, @g
    FMUL F2, F1, F12
    FMUL F3, F3, F11
    FSUB F2, F2, F3
    ST.F [R18 + #131094], F2, @g
    ST [R18 + #131124], R19, @g
    FMUL F2, F1, F10
    FMUL F3, F0, F9
    FSUB F2, F2, F3
    ST.F [R18 + #131126], F2, @g
    FMUL F0, F0, F8
    FMUL F1, F1, F7
    FSUB F0, F0, F1
    ST.F [R18 + #131130], F0, @g
    ST [R18 + #131098], R6, @g
    ST [R18 + #131100], R13, @g
    ST [R18 + #131102], R7, @g
    ST [R18 + #131104], R4, @g
    MIN16 R0, R0, R17
    MIN16 R2, R2, R15
    MIN16 R0, R0, R2
    SHL R2, R0, #4
    AND R2, R2, #983040
    ADD R1, R1, R14
    ADD R1, R1, R3
    ADD R1, R1, R20
    ADD R1, R1, R2
    XOR R15, R1, #524288
    ADD R0, R0, #65534
    AND R1, R0, #65535
    AND R0, F5, #-2147483648
    SHR R2, F6, #1
    AND R2, R2, #1073741824
    ADD R0, R0, R2
    ADD R0, R0, R1
    ADD R14, R0, #65536
L3:
    JOIN
    SHR R1, R8, #1
    SHR R0, F5, #31
    AND R2, R0, R1
    SHR R0, F6, #31
    AND R3, R0, R1
    OR R0, R3, R2
    BZ R0, L11, L12
    LD R4, [R10 + #2], @g
    LD R6, [R9 + #2], @g
    LD R7, [R12 + #2], @g
    LD R13, [R5 + #2], @g
    OR R0, R6, R4
    OR R0, R0, R7
    OR R0, R0, R13
    SHR R1, R0, #16
    SHR R17, R8, #2
    SHR R0, R14, #17
    OR R0, R0, R17
    AND R0, R0, R1
    BZ R0, L10, L12
    LD R20, [R10 + #6], @g
    LD R19, [R9 + #6], @g
    LD R21, [R12 + #6], @g
    LD R12, [R5 + #6], @g
    MOV R18, R20
    CMOV R18, R2, R19
    MOV R22, R20
    CMOV R22, R3, R12
    SHR R3, R20, #16
    SHR R0, R18, #16
    SHR R5, R21, #16
    SHR R23, R22, #16
    MIN16 R1, R20, R18
    MIN16 R2, R21, R22
    MIN16 R8, R1, R2
    MAX16 R1, R20, R18
    MAX16 R2, R21, R22
    MAX16 R1, R1, R2
    ADD R9, R1, #-8
    MIN16 R1, R3, R0
    MIN16 R2, R5, R23
    MIN16 R10, R1, R2
    MAX16 R0, R3, R0
    MAX16 R1, R5, R23
    MAX16 R0, R0, R1
    ADD R23, R0, #-8
    AND R0, R9, #65520
    ADD R1, R8, #7
    AND R1, R1, #65520
    CMP.ltu R0, R0, R1
    AND R1, R23, #65520
    ADD R2, R10, #7
    AND R2, R2, #65520
    CMP.ltu R1, R1, R2
    OR R0, R0, R1
    BZ R0, L7, L12
    MOV R0, #-2147450881
    BR L12
L7:
    SHL R0, R23, #16
    AND R23, R0, #-67108864
    FCVTS F0, R21
    FCVTS F1, R20
    FSUB F3, F0, F1
    SHR R0, R12, #16
    FCVTS F0, R0
    FCVTS F2, R3
    FSUB F4, F0, F2
    FMUL F0, F3, F4
    FCVTS F5, R5
    FSUB F5, F5, F2
    FCVTS F6, R12
    FSUB F6, F6, F1
    FMUL F7, F5, F6
    FSUB F13, F0, F7
    FCVTS F0, R19
    FSUB F7, F0, F1
    FMUL F0, F7, F5
    SHR R0, R19, #16
    FCVTS F1, R0
    FSUB F9, F1, F2
    FMUL F1, F9, F3
    FSUB F14, F0, F1
    AND R3, R10, #64512
    SHL R0, R9, #10
    AND R9, R0, #66060288
    SHR R0, R8, #6
    AND R10, R0, #1008
    SHL R0, R16, #6
    LDK R1, #17
    ADD R5, R0, R1
    SHL R0, R11, #6
    ADD R0, R0, #131072
    AND R1, R14, #65536
    CMP.eq R8, R1, #0
    CMOV R5, R8, R0
    FCVTS F12, R4
    FCVTS F8, R6
    FCVTS F1, R7
    FCVTS F0, R13
    FRCP F2, F14
    FMUL F10, F5, F2
    FMUL F11, F2, F9
    FMUL F7, F2, F7
    FMUL F9, F2, F3
    FRCP F2, F13
    FMUL F4, F4, F2
    FMUL F5, F5, F2
    FMUL F3, F3, F2
    FMUL F2, F2, F6
    MOV.F F6, #48.0
    FADD F6, F12, F6
    FSUB F8, F8, F12
    FSUB F1, F1, F12
    FSUB F0, F0, F12
    ST.F [R5], F6, @g
    FMUL F10, F8, F10
    FMUL F11, F1, F11
    FSUB F10, F10, F11
    ST.F [R5 + #2], F10, @g
    FMUL F7, F1, F7
    FMUL F8, F8, F9
    FSUB F7, F7, F8
    ST.F [R5 + #4], F7, @g
    ST.F [R5 + #34], F6, @g
    FMUL F4, F1, F4
    FMUL F5, F0, F5
    FSUB F4, F4, F5
    ST.F [R5 + #36], F4, @g
    FMUL F0, F0, F3
    FMUL F1, F1, F2
    FSUB F0, F0, F1
    ST.F [R5 + #38], F0, @g
    LDK F3, #18
    ST.F [R5 + #6], F3, @g
    MOV.F F0, #0.0
    ST.F [R5 + #8], F0, @g
    ST.F [R5 + #10], F0, @g
    LDK F2, #19
    ST.F [R5 + #12], F2, @g
    ST.F [R5 + #14], F0, @g
    ST.F [R5 + #16], F0, @g
    MOV.F F1, #1.0
    ST.F [R5 + #18], F1, @g
    ST.F [R5 + #20], F0, @g
    ST.F [R5 + #22], F0, @g
    ST.F [R5 + #40], F3, @g
    ST.F [R5 + #42], F0, @g
    ST.F [R5 + #44], F0, @g
    ST.F [R5 + #46], F2, @g
    ST.F [R5 + #48], F0, @g
    ST.F [R5 + #50], F0, @g
    ST.F [R5 + #52], F1, @g
    ST.F [R5 + #54], F0, @g
    ST.F [R5 + #58], F0, @g
    ST [R5 + #26], R20, @g
    ST [R5 + #28], R18, @g
    ST [R5 + #30], R21, @g
    ST [R5 + #32], R22, @g
    MIN16 R0, R4, R6
    MIN16 R1, R7, R13
    MIN16 R0, R0, R1
    SHL R1, R0, #4
    ADD R1, R1, #768
    AND R2, R1, #983040
    ADD R1, R9, R10
    ADD R1, R1, R3
    ADD R1, R1, R23
    ADD R1, R1, R2
    XOR R2, R1, #524288
    ADD R0, R0, #46
    AND R1, R0, #65535
    AND R0, F14, #-2147483648
    SHR R3, F13, #1
    AND R3, R3, #1073741824
    ADD R0, R0, R3
    ADD R0, R0, R1
    ADD R1, R0, #65536
    XOR R0, R8, #1
    BZ R0, L9, L12
    ST [R5 + #56], R1, @g
    ST [R5 + #24], R1, @g
    MOV R0, R2
    BR L12
L9:
    MOV R0, #-2147450881
    MOV R14, R1
    MOV R15, R2
    BR L12
L10:
    MOV R0, #-2147450881
    BR L12
L11:
    SHR R17, R8, #2
    MOV R0, #-2147450881
L12:
    JOIN
    SHL R1, R11, #6
    ST [R1 + #131128], R14, @g ; last
    ST [R1 + #131096], R14, @g ; last
    SHL R1, R11, #1
    LDK R2, #16
    ADD R1, R1, R2
    ST [R1], R15, @g
    BZ R17, L14, L14
    SHL R1, R16, #1
    LDK R2, #20
    ADD R1, R1, R2
    ST [R1], R0, @g
L14:
    JOIN
    EXIT
