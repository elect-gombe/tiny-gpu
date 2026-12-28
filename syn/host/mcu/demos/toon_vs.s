; toon.cpp: a vertex of the model
; SHC_SEED=1 python3 tools/shc/shc.py shaders/toon.cpp -f toon_vs -o syn/host/mcu/demos/toon_vs.s
    SHL R0, R29, #2
    ADD R0, R0, R31
    SHL R5, R0, #5
    LD.F F6, [R5 + #131076], @s
    LDK R1, #31
    LD.F F0, [R5 + #131074], @s
    LD.F F1, [R5 + #131072], @s
    LD.F F3, [R5 + #131082], @s
    SHL R0, R0, #3
    ADD R0, R0, R1
    LD.F F4, [R5 + #131080], @s
    MOV.F F5, #-0.0
    FMA F8, F4, F5, #27
    FMA F7, F1, F5, #17
    FMAC F9, F6, #17
    LD.F F2, [R5 + #131078], @s
    FMA F1, F1, F9, #18
    FMA F9, F2, F8, #26
    FMA F7, F6, F7, #19
    FMA F6, F2, F5, #17
    FMA F2, F2, F5, #18
    FRCP F1, F1
    MOV R6, #131072
    FMUL F0, F0, F1
    FMAC F5, F0, #23
    FMUL F0, F4, F0
    FCVTI R1, F5
    FMA F2, F3, F2, #17
    FMA F6, F3, F6, #19
    FMUL F7, F7, F1
    FMUL F8, F6, F7
    FMAC F7, F7, #21
    FMA F9, F3, F9, #28
    SHL R1, R1, #16
    FCVTI R2, F7
    FMAC F3, F1, #25
    LD.F F1, [R5 + #131084], @s
    ADD R2, R1, R2
    ST.F [R0 + #4], F9, @p
    FADD F2, F2, F8
    FMAI R3, F6, F7, #29
    FMAI R1, F4, F5, #30
    FCVTI R4, F3
    FADD F0, F0, F2
    ST [R0], R2, @p
    SHL R1, R1, #16
    CMPF.lt R2, F0, F1
    SHL R2, R2, #16
    ST [R5 + #131096], R6, @s
    ADD R2, R2, R4
    ADD R1, R1, R3
    ST [R0 + #2], R2, @p
    ST [R0 + #6], R1, @p
    EXIT
