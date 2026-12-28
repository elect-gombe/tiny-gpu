; toon.cpp: with SHADOW=1: a vertex of the model, and is it in the shadow
; SHC_SEED=2 python3 tools/shc/shc.py shaders/toon.cpp -f toon_vs_shadow -o syn/host/mcu/demos/toon_vs_shadow.s
    SHL R0, R29, #2
    MOV.F F3, #9.0
    ADD R0, R0, R31
    SHL R1, R0, #5
    SHL R0, R0, #3
    LD.F F17, [R1 + #131078], @s
    MOV.F F14, #-0.0
    LD.F F2, [R1 + #131076], @s
    LD.F F0, [R1 + #131072], @s
    FMA F1, F0, F14, #17
    LDK R2, #31
    FMA F3, F2, F3, #17
    FMA F11, F17, F0, #30
    LD.F F16, [R1 + #131082], @s
    FMA F0, F0, F3, #18
    FMA F7, F2, F1, #19
    MOV.F F12, #64.0
    LD.F F4, [R1 + #131074], @s
    FRCP F5, F0
    LD.F F0, [R1 + #131080], @s
    ADD R0, R0, R2
    MOV.F F10, #32.0
    FMUL F8, F4, F5
    FMA F3, F17, F14, #18
    FMA F1, F0, F14, #27
    FMA F6, F16, F2, #30
    FMAC F2, F8, #23
    FMA F4, F0, F4, #30
    FMUL F15, F7, F5
    FMAC F13, F15, #21
    FMA F9, F6, F14, #26
    FCVTI R3, F13
    FCVTI R2, F2
    FMA F7, F0, F14, #29
    FMA F6, F6, F14, #28
    SHL R2, R2, #16
    FMA F6, F11, F6, #26
    FMA F4, F4, F14, #27
    FMA F11, F11, F14, #28
    ADD R4, R2, R3
    FSUB F9, F9, F11
    FSUB F11, F4, F6
    FMA F1, F17, F1, #26
    FMAI R3, F11, F12, #16
    FMAI R2, F9, F10, #16
    SHL R2, R2, #10
    FMUL F0, F0, F8
    ADD R2, R3, R2
    ST [R0], R4, @p
    FMA F3, F16, F3, #17
    FMAC F5, F5, #25
    AND R2, R2, #-2
    LD R2, [R2 + #7274496], @g
    SHL R3, R3, #4
    FSUB F2, F2, F7
    SHR R2, R2, R3
    FADD F7, F4, F6
    FCVTS F4, R2
    FMA F6, F16, F1, #28
    LD.F F1, [R1 + #131084], @s
    FADD F4, F4, F7
    AND R3, F4, #-2147483648
    FMA F4, F17, F14, #17
    MOV R2, #131072
    OR R3, R3, F6
    ST [R0 + #4], R3, @p
    FMA F4, F16, F4, #19
    ST [R1 + #131096], R2, @s
    FCVTI R4, F5
    FMUL F5, F4, F15
    FADD F3, F3, F5
    FMAI R3, F4, F13, #29
    FADD F0, F0, F3
    FCVTI R2, F2
    CMPF.lt R1, F0, F1
    SHL R1, R1, #16
    SHL R2, R2, #16
    ADD R1, R1, R4
    ADD R2, R2, R3
    ST [R0 + #6], R2, @p
    ST [R0 + #2], R1, @p
    EXIT
