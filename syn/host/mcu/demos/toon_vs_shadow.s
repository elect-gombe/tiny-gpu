; toon.c: with SHADOW=1: a vertex of the model, and is it in the shadow
; SHC_SEED=2 python3 tools/shc/shc.py shaders/toon.cpp -f toon_vs_shadow -o syn/host/mcu/demos/toon_vs_shadow.s
    MOV R6, #131072
    SHL R0, R29, #2
    MOV.F F16, #32.0
    ADD R0, R0, R31
    MOV.F F15, #-0.0
    SHL R3, R0, #5
    MOV.F F1, #9.0
    LDK R1, #31
    MOV.F F18, #64.0
    LD.F F5, [R3 + #131072], @s
    LD.F F0, [R3 + #131076], @s
    FMA F1, F0, F1, #17
    FMA F2, F5, F15, #17
    FMA F1, F5, F1, #18
    LD.F F10, [R3 + #131080], @s
    FMA F3, F0, F2, #19
    FRCP F2, F1
    SHL R0, R0, #3
    LD.F F1, [R3 + #131074], @s
    FMUL F11, F1, F2
    FMUL F13, F3, F2
    FMA F3, F10, F1, #30
    FMAC F1, F11, #23
    FMAC F14, F13, #21
    FMA F6, F3, F15, #27
    LD.F F17, [R3 + #131082], @s
    ADD R0, R0, R1
    LD.F F9, [R3 + #131078], @s
    FCVTI R1, F1
    SHL R4, R1, #16
    FMA F4, F9, F15, #26
    FMA F7, F9, F5, #30
    FMA F5, F17, F0, #30
    FMA F0, F5, F15, #26
    FMA F4, F10, F4, #27
    FMA F8, F7, F15, #28
    LD.F F12, [R3 + #131084], @s
    FSUB F0, F0, F8
    FCVTI R5, F14
    FMA F7, F7, F15, #26
    FMA F5, F5, F7, #28
    FMAC F2, F2, #25
    FSUB F6, F6, F5
    FMAI R2, F6, F18, #16
    FMAI R1, F0, F16, #16
    FMA F0, F9, F15, #17
    ADD R4, R4, R5
    SHL R1, R1, #10
    ADD R1, R2, R1
    SHL R2, R2, #4
    FMA F4, F17, F4, #28
    ST [R0], R4, @p
    FMA F6, F3, F5, #27
    AND R1, R1, #-2
    FMA F3, F10, F15, #29
    LD R1, [R1 + #7274496], @g
    AND R2, R2, #16
    FSUB F3, F1, F3
    SHR R2, R1, R2
    FMA F0, F17, F0, #19
    FMA F1, F17, F15, #17
    FCVTI R1, F3
    FCVTS F5, R2
    FMUL F3, F0, F13
    FMAI R5, F0, F14, #29
    FMUL F0, F10, F11
    FADD F5, F5, F6
    AND R2, F5, #-2147483648
    FMA F1, F9, F1, #18
    OR R2, R2, F4
    FADD F1, F1, F3
    FCVTI R4, F2
    FADD F0, F0, F1
    ST [R0 + #4], R2, @p
    SHL R2, R1, #16
    CMPF.lt R1, F0, F12
    SHL R1, R1, #16
    ADD R2, R2, R5
    ADD R1, R1, R4
    ST [R3 + #131096], R6, @s
    ST [R0 + #6], R2, @p
    ST [R0 + #2], R1, @p
    EXIT
