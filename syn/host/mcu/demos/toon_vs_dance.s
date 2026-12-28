; toon.c: with VMD=: a vertex of the model moved by its bones, and is it in the shadow
; SHC_SEED=5 python3 tools/shc/shc.py shaders/toon.cpp -f toon_vs_dance -o syn/host/mcu/demos/toon_vs_dance.s
    SHL R0, R29, #2
    ADD R1, R0, R31
    SHL R6, R1, #5
    LD R2, [R6 + #131086], @s
    AND R0, R2, #4095
    LD.F F17, [R0 + #8028160], @g
    LD.F F16, [R0 + #8028162], @g
    LD.F F15, [R0 + #8028164], @g
    LD.F F14, [R0 + #8028166], @g
    LD.F F13, [R0 + #8028168], @g
    LD.F F12, [R0 + #8028170], @g
    LD.F F11, [R0 + #8028172], @g
    LD.F F10, [R0 + #8028174], @g
    LD.F F9, [R0 + #8028176], @g
    LD.F F8, [R0 + #8028178], @g
    LD.F F7, [R0 + #8028180], @g
    LD.F F6, [R0 + #8028182], @g
    CMP.ltu R0, R2, #16777216
    BNZ R0, L2, L2
    XOR R3, R2, #-2147483648
    SHR R0, R2, #12
    AND R0, R0, #4095
    LD.F F1, [R0 + #8028174], @g
    MOV.F F5, #0.0078125
    LD.F F3, [R0 + #8028166], @g
    SHR R2, R3, #24
    ADD R2, R2, #-128
    FCVTS F4, R2
    LD.F F0, [R0 + #8028170], @g
    FSUB F2, F0, F12
    LD.F F23, [R0 + #8028176], @g
    LD.F F0, [R0 + #8028164], @g
    FMUL F18, F4, F5
    FSUB F3, F3, F14
    LD.F F20, [R0 + #8028160], @g
    FMUL F19, F18, F3
    FSUB F4, F0, F15
    LD.F F3, [R0 + #8028168], @g
    LD.F F0, [R0 + #8028180], @g
    FSUB F5, F1, F10
    LD.F F1, [R0 + #8028172], @g
    FADD F14, F14, F19
    FMUL F2, F18, F2
    FMUL F21, F18, F4
    LD.F F19, [R0 + #8028162], @g
    FSUB F1, F1, F11
    FSUB F4, F0, F7
    LD.F F0, [R0 + #8028178], @g
    FSUB F22, F19, F16
    FMUL F19, F18, F5
    FMUL F4, F18, F4
    FSUB F3, F3, F13
    FADD F12, F12, F2
    FSUB F0, F0, F8
    FMUL F2, F18, F1
    FMUL F5, F18, F0
    LD.F F1, [R0 + #8028182], @g
    FSUB F0, F23, F9
    FADD F7, F7, F4
    FSUB F4, F20, F17
    FMUL F3, F18, F3
    FADD F15, F15, F21
    FADD F11, F11, F2
    FMUL F2, F18, F22
    FMUL F4, F18, F4
    FADD F8, F8, F5
    FADD F10, F10, F19
    FADD F17, F17, F4
    FSUB F1, F1, F6
    FMUL F0, F18, F0
    FMUL F1, F18, F1
    FADD F13, F13, F3
    FADD F16, F16, F2
    FADD F6, F6, F1
    FADD F9, F9, F0
L2:
    JOIN
    LD.F F0, [R6 + #131072], @s
    LD.F F3, [R6 + #131074], @s
    MOV.F F20, #9.0
    FMUL F2, F0, F17
    FMUL F1, F0, F13
    FMUL F4, F3, F16
    LD.F F5, [R6 + #131076], @s
    SHL R0, R1, #3
    FMUL F26, F3, F8
    MOV.F F18, #64.0
    LDK R1, #31
    FADD F23, F2, F4
    MOV.F F19, #32.0
    FMUL F2, F5, F11
    LD.F F4, [R6 + #131080], @s
    FMUL F25, F5, F7
    FMUL F3, F3, F12
    FMUL F24, F5, F15
    FADD F1, F1, F3
    LD.F F22, [R6 + #131082], @s
    FMUL F0, F0, F9
    FMUL F3, F16, F4
    LD.F F21, [R6 + #131078], @s
    FADD F0, F0, F26
    FADD F5, F1, F2
    FMUL F1, F17, F21
    FMUL F2, F15, F22
    FADD F0, F0, F25
    FADD F1, F1, F3
    FMUL F11, F11, F22
    FMUL F3, F8, F4
    MOV.F F16, #-0.0
    FADD F15, F1, F2
    FADD F17, F6, F0
    FMUL F0, F9, F21
    FMUL F4, F12, F4
    FMUL F1, F13, F21
    ADD R0, R0, R1
    FADD F2, F23, F24
    FADD F4, F1, F4
    FMUL F1, F7, F22
    FADD F0, F0, F3
    FADD F3, F17, F20
    FADD F9, F4, F11
    FRCP F6, F3
    FADD F5, F10, F5
    FADD F2, F14, F2
    FADD F13, F0, F1
    LD.F F12, [R6 + #131084], @s
    FMUL F0, F2, F6
    FMUL F1, F5, F6
    FMA F3, F15, F2, #30
    FMA F2, F15, F16, #26
    FMAC F4, F0, #21
    FMA F5, F9, F5, #30
    FMA F11, F3, F16, #26
    FMUL F14, F9, F1
    FMAC F8, F6, #25
    FMA F7, F13, F17, #30
    FMAC F1, F1, #23
    FMUL F0, F15, F0
    FMA F2, F9, F2, #27
    FCVTI R1, F1
    FCVTI R2, F4
    FMA F10, F3, F16, #28
    SHL R1, R1, #16
    FMA F3, F13, F2, #28
    FMA F2, F9, F16, #29
    FMA F9, F7, F16, #26
    FMA F6, F5, F16, #27
    FMA F7, F7, F11, #28
    FSUB F9, F9, F10
    ADD R1, R1, R2
    MOV R4, #131072
    ST [R0], R1, @p
    FMAI R1, F9, F19, #16
    FMA F5, F5, F7, #27
    SHL R1, R1, #10
    FCVTI R5, F8
    FSUB F6, F6, F7
    FMAI R3, F6, F18, #16
    ADD R1, R3, R1
    FMAI R2, F15, F4, #29
    SHL R3, R3, #4
    AND R1, R1, #-2
    LD R1, [R1 + #7274496], @g
    AND R3, R3, #16
    SHR R1, R1, R3
    FCVTS F4, R1
    FADD F0, F13, F0
    FADD F4, F4, F5
    AND R1, F4, #-2147483648
    OR R1, R1, F3
    ST [R0 + #4], R1, @p
    FADD F0, F14, F0
    FSUB F1, F1, F2
    FCVTI R1, F1
    CMPF.lt R3, F0, F12
    SHL R3, R3, #16
    SHL R1, R1, #16
    ADD R3, R3, R5
    ST [R6 + #131096], R4, @s
    ST [R0 + #2], R3, @p
    ADD R1, R1, R2
    ST [R0 + #6], R1, @p
    EXIT
