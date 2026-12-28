; toon.cpp: depth, a place in the texture and the light, each a plane over the screen (C[0..2] depth, C[3..5] u, C[6..8] v, C[9..11] light); where the light is below 0 the texel is darker (SHADE)
    FMAC F2, F0, #1
    FMAI R4, F1, F2, #2         ; depth
    FMAC F3, F0, #4
    FMAI R6, F1, F3, #5         ; u, 1/256 of a texel
    FMAC F4, F0, #7
    FMAI R7, F1, F4, #8         ; v
    TEX R5, R6, R7
    FMAC F5, F0, #10
    FMAI R8, F1, F5, #11        ; light
    SHADE R5, R5, R8
    EMITRZ R5, R4
