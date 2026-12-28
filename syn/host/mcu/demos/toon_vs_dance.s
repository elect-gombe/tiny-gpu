; toon.cpp: with VMD=: a vertex of the model moved by its bones, and is it in the shadow
; SHC_SEED=4 python3 tools/shc/shc.py shaders/toon.cpp -f toon_vs_dance -o syn/host/mcu/demos/toon_vs_dance.s
    SHL R0, R29, #2
    ADD R2, R0, R31
    SHL R6, R2, #5
    LD R3, [R6 + #131086], @s
    AND R1, R3, #4095
    LD.F F12, [R1 + #8028172], @g
    LD.F F9, [R1 + #8028178], @g
    LD.F F8, [R1 + #8028180], @g
    CMP.ltu R0, R3, #16777216
    LD.F F17, [R1 + #8028162], @g
    LD.F F15, [R1 + #8028166], @g
    LD.F F14, [R1 + #8028168], @g
    LD.F F18, [R1 + #8028160], @g
    LD.F F16, [R1 + #8028164], @g
    LD.F F7, [R1 + #8028182], @g
    LD.F F13, [R1 + #8028170], @g
    LD.F F11, [R1 + #8028174], @g
    LD.F F10, [R1 + #8028176], @g
    BNZ R0, L2, L2
    SHR R0, R3, #12
    AND R0, R0, #4095
    LD.F F1, [R0 + #8028160], @g
    LD.F F22, [R0 + #8028174], @g
    LD.F F25, [R0 + #8028172], @g
    SHR R1, R3, #24
    XOR R1, R1, #128
    SUB R1, R1, #128
    MOV.F F4, #0.0078125
    LD.F F3, [R0 + #8028168], @g
    LD.F F2, [R0 + #8028170], @g
    FCVTS F0, R1
    LD.F F21, [R0 + #8028180], @g
    LD.F F5, [R0 + #8028162], @g
    FMUL F20, F0, F4
    LD.F F0, [R0 + #8028164], @g
    FSUB F0, F0, F16
    LD.F F23, [R0 + #8028182], @g
    FSUB F2, F2, F13
    FSUB F4, F1, F18
    LD.F F1, [R0 + #8028166], @g
    FMUL F19, F20, F2
    LD.F F2, [R0 + #8028178], @g
    FSUB F3, F3, F14
    FSUB F6, F2, F9
    FMUL F24, F20, F0
    LD.F F0, [R0 + #8028176], @g
    FSUB F2, F25, F12
    FSUB F26, F21, F8
    FSUB F1, F1, F15
    FMUL F21, F20, F3
    FSUB F0, F0, F10
    FMUL F1, F20, F1
    FMUL F25, F20, F2
    FSUB F3, F5, F17
    FADD F15, F15, F1
    FMUL F6, F20, F6
    FMUL F5, F20, F0
    FMUL F4, F20, F4
    FMUL F0, F20, F26
    FSUB F1, F23, F7
    FADD F16, F16, F24
    FSUB F2, F22, F11
    FADD F14, F14, F21
    FADD F9, F9, F6
    FMUL F3, F20, F3
    FADD F10, F10, F5
    FMUL F2, F20, F2
    FMUL F1, F20, F1
    FADD F12, F12, F25
    FADD F18, F18, F4
    FADD F13, F13, F19
    FADD F17, F17, F3
    FADD F11, F11, F2
    FADD F7, F7, F1
    FADD F8, F8, F0
L2:
    JOIN
    LD.F F1, [R6 + #131074], @s
    SHL R1, R2, #3
    FMUL F4, F1, F17
    LD.F F6, [R6 + #131072], @s
    MOV.F F20, #-0.0
    LD.F F5, [R6 + #131076], @s
    FMUL F2, F6, F18
    FMUL F0, F6, F14
    FMUL F3, F5, F16
    LD.F F24, [R6 + #131080], @s
    FADD F2, F2, F4
    FADD F4, F2, F3
    LD.F F19, [R6 + #131084], @s
    FMUL F2, F5, F12
    LDK R0, #31
    LD.F F23, [R6 + #131078], @s
    FMUL F3, F1, F13
    FMUL F22, F5, F8
    FADD F5, F15, F4
    FADD F0, F0, F3
    FMUL F21, F10, F23
    FMUL F15, F18, F23
    FMUL F3, F1, F9
    FMUL F1, F6, F10
    LD.F F18, [R6 + #131082], @s
    FADD F1, F1, F3
    FADD F4, F0, F2
    FMUL F6, F16, F18
    FMUL F10, F17, F24
    FMUL F3, F13, F24
    FMUL F0, F9, F24
    FMUL F2, F14, F23
    FADD F17, F15, F10
    FADD F1, F1, F22
    FADD F15, F11, F4
    FADD F3, F2, F3
    FADD F1, F7, F1
    FADD F0, F21, F0
    MOV.F F2, #9.0
    FADD F2, F1, F2
    FRCP F14, F2
    MOV R5, #131072
    ADD R0, R0, R1
    MOV.F F7, #64.0
    FMUL F9, F15, F14
    FMUL F2, F8, F18
    FMUL F10, F5, F14
    FMUL F4, F12, F18
    FADD F12, F3, F4
    FADD F13, F0, F2
    FMAC F16, F9, #23
    FMAC F11, F10, #21
    FCVTI R2, F11
    FCVTI R1, F16
    FADD F8, F17, F6
    FMA F4, F8, F5, #30
    SHL R1, R1, #16
    ADD R2, R1, R2
    FMA F0, F12, F20, #27
    FMA F3, F13, F1, #30
    FMA F1, F8, F0, #26
    FMA F0, F12, F15, #30
    FMA F2, F3, F20, #26
    FMA F6, F3, F20, #28
    FMA F5, F4, F20, #28
    MOV.F F3, #32.0
    FMA F6, F4, F6, #26
    FMA F0, F0, F20, #27
    FADD F4, F0, F6
    FSUB F0, F0, F6
    FSUB F2, F2, F5
    FMAI R1, F2, F3, #16
    ST [R0], R2, @p
    FMAI R2, F0, F7, #16
    FMAC F2, F14, #25
    SHL R1, R1, #10
    FMA F0, F12, F20, #29
    ADD R1, R2, R1
    AND R1, R1, #-2
    SHL R2, R2, #4
    LD R1, [R1 + #7274496], @g
    FMA F1, F13, F1, #28
    SHR R1, R1, R2
    FSUB F0, F16, F0
    FCVTS F3, R1
    FCVTI R4, F2
    FCVTI R2, F0
    FMUL F2, F8, F10
    FMUL F0, F12, F9
    FADD F2, F13, F2
    FADD F3, F3, F4
    AND R1, F3, #-2147483648
    FADD F0, F0, F2
    OR R3, R1, F1
    CMPF.lt R1, F0, F19
    ST [R0 + #4], R3, @p
    SHL R1, R1, #16
    FMAI R3, F8, F11, #29
    ST [R6 + #131096], R5, @s
    SHL R2, R2, #16
    ADD R1, R1, R4
    ADD R2, R2, R3
    ST [R0 + #6], R2, @p
    ST [R0 + #2], R1, @p
    EXIT
