; knot.cpp: depth, and a place in the texture, each a plane over the screen: a + b dx + c dy (C[0..2] depth, C[3..5] u, C[6..8] v)
    FMAC F2, F0, #1             ; C[1] * dx + C[0]
    FMAI R4, F1, F2, #2         ; int16(C[2] * dy + F2): depth
    FMAC F3, F0, #4
    FMAI R6, F1, F3, #5         ; u, 1/256 of a texel
    FMAC F4, F0, #7
    FMAI R7, F1, F4, #8         ; v
    TEX R5, R6, R7
    EMITRZ R5, R4
