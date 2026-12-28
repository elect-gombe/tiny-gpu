; toon.c: with VMD=: a vertex of the coarse model moved by its bones, from the light
; python3 tools/shc/shc.py shaders/toon.cpp -f toon_light_vs_dance -o syn/host/mcu/demos/toon_light_vs_dance.s
    SHL R0, R29, #2
    ADD R2, R0, R31
    SHL R3, R2, #5
    LD R4, [R3 + #131078], @s
    CMP.ltu R0, R4, #16777216
    AND R1, R4, #4095
    LD.F F9, [R1 + #8028178], @g
    LD.F F15, [R1 + #8028166], @g
    LD.F F17, [R1 + #8028162], @g
    LD.F F12, [R1 + #8028172], @g
    LD.F F8, [R1 + #8028180], @g
    LD.F F16, [R1 + #8028164], @g
    LD.F F11, [R1 + #8028174], @g
    LD.F F18, [R1 + #8028160], @g
    LD.F F7, [R1 + #8028182], @g
    LD.F F14, [R1 + #8028168], @g
    LD.F F10, [R1 + #8028176], @g
    LD.F F13, [R1 + #8028170], @g
    BNZ R0, L2, L2
    SHR R0, R4, #12
    XOR R1, R4, #-2147483648
    AND R0, R0, #4095
    LD.F F3, [R0 + #8028174], @g
    SHR R1, R1, #24
    ADD R1, R1, #-128
    MOV.F F4, #0.0078125
    LD.F F0, [R0 + #8028164], @g
    FSUB F2, F0, F16
    LD.F F1, [R0 + #8028162], @g
    FCVTS F0, R1
    FMUL F21, F0, F4
    LD.F F0, [R0 + #8028166], @g
    FSUB F3, F3, F11
    LD.F F23, [R0 + #8028176], @g
    FMUL F5, F21, F3
    FMUL F19, F21, F2
    FSUB F3, F1, F17
    LD.F F2, [R0 + #8028172], @g
    LD.F F6, [R0 + #8028178], @g
    FSUB F4, F0, F15
    LD.F F1, [R0 + #8028170], @g
    LD.F F0, [R0 + #8028160], @g
    FMUL F20, F21, F4
    FMUL F4, F21, F3
    LD.F F3, [R0 + #8028180], @g
    FADD F17, F17, F4
    FSUB F0, F0, F18
    FSUB F1, F1, F13
    FMUL F4, F21, F0
    LD.F F0, [R0 + #8028182], @g
    FADD F18, F18, F4
    FSUB F22, F3, F8
    FSUB F3, F2, F12
    LD.F F4, [R0 + #8028168], @g
    FADD F11, F11, F5
    FSUB F2, F23, F10
    FSUB F4, F4, F14
    FMUL F2, F21, F2
    FMUL F5, F21, F3
    FMUL F3, F21, F1
    FSUB F0, F0, F7
    FSUB F1, F6, F9
    FMUL F0, F21, F0
    FMUL F6, F21, F4
    FMUL F4, F21, F1
    FMUL F1, F21, F22
    FADD F14, F14, F6
    FADD F12, F12, F5
    FADD F9, F9, F4
    FADD F13, F13, F3
    FADD F10, F10, F2
    FADD F8, F8, F1
    FADD F7, F7, F0
    FADD F16, F16, F19
    FADD F15, F15, F20
L2:
    JOIN
    LD.F F4, [R3 + #131074], @s
    LD.F F3, [R3 + #131076], @s
    LD.F F0, [R3 + #131072], @s
    FMUL F9, F4, F9
    FMUL F2, F0, F18
    FMUL F1, F0, F10
    FMUL F5, F3, F8
    FMUL F8, F4, F17
    FMUL F6, F4, F13
    FMUL F4, F3, F16
    FMUL F0, F0, F14
    SHL R0, R2, #3
    FMUL F3, F3, F12
    LDK R1, #31
    FADD F1, F1, F9
    FADD F2, F2, F8
    FADD F0, F0, F6
    FADD F1, F1, F5
    FADD F2, F2, F4
    FADD F0, F0, F3
    FADD F2, F15, F2
    FADD F4, F7, F1
    FADD F0, F11, F0
    FMAC F3, F4, #20
    FMAC F1, F4, #24
    FMAC F4, F4, #17
    ADD R0, R0, R1
    FMA F1, F2, F1, #25
    FMAI R2, F2, F4, #18
    FMA F2, F2, F3, #21
    FMAI R1, F0, F2, #22
    SHL R5, R2, #16
    FMAI R4, F0, F1, #26
    MOV R2, #131072
    ADD R1, R1, R5
    ST [R0 + #2], R4, @p
    ST [R3 + #131096], R2, @s
    ST [R0], R1, @p
    EXIT
