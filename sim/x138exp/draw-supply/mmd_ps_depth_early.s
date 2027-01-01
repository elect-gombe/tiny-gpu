    LDK R8, #9
    FMAC F5, F0, #1
    VOTE R8
    BRALL L9
    FMAC F2, F0, #4
    FMAC F3, F0, #7
    FMAC F4, F0, #10
    FMA F2, F1, F2, #5
    FMA F3, F1, F3, #8
    FMAI R1, F1, F4, #11
    FMAI R11, F1, F5, #2
    SHL R0, R8, #1
    TEX.LF R12, F2, F3
    ADD R9, R1, #31808
    VOTE R0
    BRALL L7
    MOV.F F2, #4.0
    SHR R2, R8, #14
    FMUL F3, F0, F2
    LDK R4, #11
    LDK R1, #10
    FMUL F2, F1, F2
    AND R3, R8, #65504
    SHL R10, R8, #2
    FCVTI R7, F3
    FCVTI R6, F2
    SHL R5, R8, #8
    MUL R1, R1, R7
    MUL R4, R4, R6
    ADD R1, R1, R3
    MOV R3, #8192
    ADD R1, R1, R4
    MAX16 R3, R1, R3
    CMOV R3, R2, #8192
    AND R2, R5, #1792
    HADD565 R12, R12, R3
    VOTE R10
    BRALL L4
    MOV R5, #0
    MAX16 R1, R1, R5
    SHR R5, R8, #13
    ADD R1, R1, #8192
    CMOV R1, R5, R2
    BR L5
L4:
    MOV R1, R2
    VOTE R9
    BRALL L10
L5:
    SHL R5, R9, #2
    ADD R6, R5, #24320
    TEX R3, R6, R1
    MOD565 R12, R12, R3
    EMITRZ R12, R11
L7:
    VOTE R9
    BRALL L10
    AND R3, R8, #32767
    SHL R0, R9, #2
    ADD R1, R0, #24320
    TEX R4, R1, R3
    MOD565 R12, R12, R4
    EMITRZ R12, R11
L9:
    LDK R12, #10
    FMAI R11, F1, F5, #2
L10:
    EMITRZ R12, R11
