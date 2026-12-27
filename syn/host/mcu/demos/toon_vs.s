; toon.c: a vertex of the model
; SHC_SEED=1 python3 tools/shc/shc.py shaders/toon.cpp -f toon_vs -o syn/host/mcu/demos/toon_vs.s
    SHL R0, R29, #2
    ADD R0, R0, R31
    SHL R5, R0, #5
    LD.F F5, [R5 + #131078], @s
    LD.F F6, [R5 + #131072], @s
    MOV.F F9, #-0.0
    LD.F F2, [R5 + #131076], @s
    FMA F3, F5, F9, #17
    FMAC F8, F2, #17
    LDK R1, #31
    LD.F F4, [R5 + #131074], @s
    FMA F7, F6, F9, #17
    LD.F F1, [R5 + #131080], @s
    LD.F F0, [R5 + #131082], @s
    FMA F6, F6, F8, #18
    FMA F2, F2, F7, #19
    SHL R0, R0, #3
    FRCP F8, F6
    FMUL F7, F4, F8
    FMUL F6, F2, F8
    ADD R0, R0, R1
    FMAC F4, F6, #21
    FMAC F2, F7, #23
    FCVTI R1, F2
    FCVTI R2, F4
    FMAC F10, F8, #25
    FMA F8, F5, F9, #26
    FMA F9, F0, F9, #17
    SHL R1, R1, #16
    ADD R3, R1, R2
    FCVTI R2, F10
    FMA F3, F0, F3, #19
    FMA F8, F1, F8, #27
    FMAI R1, F1, F2, #30
    LD.F F2, [R5 + #131084], @s
    FMA F5, F5, F9, #18
    FMA F0, F0, F8, #28
    FMUL F6, F3, F6
    FMUL F1, F1, F7
    MOV R6, #131072
    FADD F5, F5, F6
    FADD F1, F1, F5
    ST [R0], R3, @p
    SHL R3, R1, #16
    FMAI R4, F3, F4, #29
    CMPF.lt R1, F1, F2
    SHL R1, R1, #16
    ST [R5 + #131096], R6, @s
    ST.F [R0 + #4], F0, @p
    ADD R3, R3, R4
    ST [R0 + #6], R3, @p
    ADD R1, R1, R2
    ST [R0 + #2], R1, @p
    EXIT
