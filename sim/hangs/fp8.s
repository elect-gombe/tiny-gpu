        CONST R2, #0
        CONST R1, #1
        CONST R3, #8
        CONST R6, #16
        MUL R5, %threadIdx, R6
        MUL R4, %blockIdx, R6
        SHL R4, R4, R1
        SHL R4, R4, R1
        ADD R5, R5, R4
        CONST.F F1, #16384
        CONST.F F2, #16448
        CONST.F F3, #16256
    L1:
        CONST.F F14, #16256
        ADD R4, R2, R2
        ADD R2, R2, R1
        ADD R4, R4, R5
        CMP R2, R3
        FMUL.32 F20, F1, F2
        FMUL.32 F10, F1, F2
        FMUL.32 F11, F1, F2
        FMUL.32 F12, F1, F2
        FMUL.32 F14, F1, F2
        FMUL.32 F13, F1, F2
        FMUL.32 F17, F1, F2
        FMUL.32 F18, F1, F2
        FMUL.32 F19, F1, F2
        FMUL.32 F16, F14, F1
        STR.F R4, F16, #0
        BRnp L1
        RET
