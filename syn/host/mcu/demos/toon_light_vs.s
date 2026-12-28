; toon.cpp: with SHADOW=1: a vertex of the coarse model, from the light
; SHC_SEED=1 python3 tools/shc/shc.py shaders/toon.cpp -f toon_light_vs -o syn/host/mcu/demos/toon_light_vs.s
    SHL R0, R29, #2
    ADD R0, R0, R31
    SHL R1, R0, #5
    LD.F F3, [R1 + #131076], @s
    FMAC F0, F3, #17
    MOV R3, #131072
    FMAC F2, F3, #20
    LD.F F1, [R1 + #131072], @s
    FMAC F3, F3, #24
    SHL R0, R0, #3
    FMAI R2, F1, F0, #18
    LDK R4, #31
    LD.F F0, [R1 + #131074], @s
    FMA F2, F1, F2, #21
    FMA F1, F1, F3, #25
    ST [R1 + #131096], R3, @s
    FMAI R1, F0, F2, #22
    FMAI R3, F0, F1, #26
    SHL R2, R2, #16
    ADD R0, R0, R4
    ST [R0 + #2], R3, @p
    ADD R1, R1, R2
    ST [R0], R1, @p
    EXIT
