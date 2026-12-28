; toon.cpp: with VMD=: a vertex of the coarse model moved by its bones, from the light
; python3 tools/shc/shc.py shaders/toon.cpp -f toon_light_vs_dance -o syn/host/mcu/demos/toon_light_vs_dance.s
    SHL R0, R29, #2
    ADD R2, R0, R31
    SHL R3, R2, #5
    LD R4, [R3 + #131078], @s
    CMP.ltu R0, R4, #16777216
    AND R1, R4, #4095
    LD.F F7, [R1 + #8028178], @g
    LD.F F13, [R1 + #8028166], @g
    LD.F F15, [R1 + #8028162], @g
    LD.F F10, [R1 + #8028172], @g
    LD.F F6, [R1 + #8028180], @g
    LD.F F14, [R1 + #8028164], @g
    LD.F F9, [R1 + #8028174], @g
    LD.F F16, [R1 + #8028160], @g
    LD.F F5, [R1 + #8028182], @g
    LD.F F12, [R1 + #8028168], @g
    LD.F F8, [R1 + #8028176], @g
    LD.F F11, [R1 + #8028170], @g
    BNZ R0, L2, L2
    SHR R1, R4, #24
    SHR R0, R4, #12
    XOR R1, R1, #128
    AND R0, R0, #4095
    SUB R1, R1, #128
    LD.F F1, [R0 + #8028176], @g
    FCVTS F2, R1
    LD.F F18, [R0 + #8028164], @g
    LD.F F0, [R0 + #8028166], @g
    MOV.F F3, #0.0078125
    LD.F F23, [R0 + #8028178], @g
    FMUL F19, F2, F3
    FSUB F4, F0, F13
    LD.F F2, [R0 + #8028162], @g
    LD.F F0, [R0 + #8028172], @g
    LD.F F3, [R0 + #8028168], @g
    FMUL F17, F19, F4
    FSUB F1, F1, F8
    FSUB F4, F2, F15
    LD.F F2, [R0 + #8028170], @g
    FSUB F22, F18, F14
    FSUB F3, F3, F12
    FMUL F20, F19, F4
    LD.F F21, [R0 + #8028174], @g
    FSUB F2, F2, F11
    FMUL F1, F19, F1
    FMUL F18, F19, F3
    LD.F F3, [R0 + #8028182], @g
    FADD F8, F8, F1
    FSUB F0, F0, F10
    FSUB F1, F23, F7
    FMUL F4, F19, F1
    FMUL F0, F19, F0
    LD.F F1, [R0 + #8028180], @g
    FADD F7, F7, F4
    FMUL F4, F19, F2
    FMUL F2, F19, F22
    FADD F11, F11, F4
    FSUB F3, F3, F5
    FADD F14, F14, F2
    FSUB F2, F1, F6
    FADD F10, F10, F0
    FSUB F0, F21, F9
    LD.F F1, [R0 + #8028160], @g
    FMUL F3, F19, F3
    FMUL F2, F19, F2
    FADD F15, F15, F20
    FSUB F1, F1, F16
    FADD F5, F5, F3
    FMUL F1, F19, F1
    FMUL F0, F19, F0
    FADD F12, F12, F18
    FADD F6, F6, F2
    FADD F16, F16, F1
    FADD F13, F13, F17
    FADD F9, F9, F0
L2:
    JOIN
    LD.F F1, [R3 + #131072], @s
    LD.F F3, [R3 + #131076], @s
    LDK R0, #31
    LD.F F17, [R3 + #131074], @s
    SHL R1, R2, #3
    FMUL F2, F1, F8
    FMUL F0, F1, F12
    FMUL F12, F17, F7
    FMUL F4, F3, F10
    FMUL F1, F1, F16
    FMUL F7, F17, F15
    FMUL F8, F17, F11
    MOV R5, #131072
    FADD F2, F2, F12
    FMUL F6, F3, F6
    ADD R0, R0, R1
    FADD F0, F0, F8
    FADD F1, F1, F7
    FMUL F3, F3, F14
    FADD F2, F2, F6
    FADD F0, F0, F4
    FADD F1, F1, F3
    FADD F3, F5, F2
    FMAC F4, F3, #17
    FMAC F2, F3, #20
    FADD F0, F9, F0
    FADD F1, F13, F1
    FMAC F3, F3, #24
    FMAI R1, F1, F4, #18
    FMA F2, F1, F2, #21
    FMA F1, F1, F3, #25
    SHL R4, R1, #16
    FMAI R1, F0, F2, #22
    FMAI R2, F0, F1, #26
    ST [R3 + #131096], R5, @s
    ADD R1, R1, R4
    ST [R0 + #2], R2, @p
    ST [R0], R1, @p
    EXIT
