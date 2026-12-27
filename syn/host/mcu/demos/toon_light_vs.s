; toon.c: with SHADOW=1: a vertex of the coarse model, from the light
; SHC_SEED=1 python3 tools/shc/shc.py shaders/toon.cpp -f toon_light_vs -o syn/host/mcu/demos/toon_light_vs.s
    SHL R0, R29, #2
    ADD R0, R0, R31
    SHL R2, R0, #5
    LD.F F2, [R2 + #131076], @s
    SHL R0, R0, #3
    FMAC F1, F2, #17
    LD.F F0, [R2 + #131072], @s
    FMAC F3, F2, #24
    LDK R1, #31
    FMA F4, F0, F3, #25
    FMAC F3, F2, #20
    ADD R0, R0, R1
    LD.F F2, [R2 + #131074], @s
    MOV R3, #131072
    FMAI R1, F2, F4, #26
    FMA F3, F0, F3, #21
    ST [R0 + #2], R1, @p
    FMAI R1, F2, F3, #22
    ST [R2 + #131096], R3, @s
    FMAI R2, F0, F1, #18
    SHL R2, R2, #16
    ADD R1, R1, R2
    ST [R0], R1, @p
    EXIT
