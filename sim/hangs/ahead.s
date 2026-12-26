        CONST R1, #1
        CONST R2, #2
        CONST R5, #5
        CONST R8, #16
        CONST R9, #16
        CONST R10, #255
        SHL R3, %blockIdx, R2
        ADD R3, R3, %threadIdx
        CONST R7, #0
    L2:
        AND R11, R3, R10
        SHL R11, R11, R5
        LDR R12, R11, #0, @2
        STR R11, R2, #25, @2
        ADD R3, R3, R8
        SUB R9, R9, R1
        CMP R9, R7
        BRnp L2
        RET
