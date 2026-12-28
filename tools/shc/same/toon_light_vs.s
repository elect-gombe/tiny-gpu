; toon.cpp with SHADOW=1: a vertex of the coarse model as the light sees it, for the map of depths
; In: slot i of the shared memory (its DMA brings it): place (3 floats). Out: vertex memory, the ring of toon_vs.s: x | y << 16 in the map (1/16 texel); depth (16 bits with a sign)
; C[16] C[17] C[18] x: middle, times z, times x; C[19 .. 22] y: middle, times z, x, y; C[23 .. 26] the depth: bias, times z, x, y; as an integer C[31] the place of the launch's first vertex in the ring
    MUL R1, R29, #4
    ADD R1, R1, R31
    SHL R2, R1, #5
    LDK R3, #31
    SHL R4, R1, #3
    ADD R3, R3, R4
    LD F1, [R2 + #131072], @g
    LD F2, [R2 + #131074], @g
    LD F3, [R2 + #131076], @g
    FMAC F4, F3, #17
    FMA F4, F1, F4, #18
    FMAC F5, F3, #20
    FMA F5, F1, F5, #21
    FMA F5, F2, F5, #22
    FMAC F6, F3, #24
    FMA F6, F1, F6, #25
    FMA F6, F2, F6, #26
    FCVTI R6, F4
    FCVTI R5, F5
    FCVTI R7, F6
    SHL R6, R6, #16
    OR R5, R5, R6
    ST [R3], R5, @g
    ST [R3 + #2], R7, @g
    MOV R11, #131072
    ST [R2 + #131096], R11, @g
    EXIT
