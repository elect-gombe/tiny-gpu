; shaders/demos/terrain.cpp: terrain_vs
; python3 tools/shc/shc.py shaders/demos/terrain.cpp -f terrain_vs -o syn/host/mcu/demos/terrain_vs.s
    SHL R0, R29, #2
    ADD R1, R0, R31
    SHR R3, R1, #5
    AND R2, R1, #31
    SHL R0, R3, #7
    SHL R4, R2, #1
    ADD R6, R4, R0
    LD R5, [R6 + #6815744], @g
    MOV R9, #0
    MOV R7, #23
    CMP.lt R0, R5, #170
    BNZ R0, L2, L3
    LD R8, [R6 + #6815872], @g
    FCVTS F0, R5
    LD R4, [R6 + #6815746], @g
    FCVTS F1, R8
    FCVTS F4, R4
    MOV.F F2, #0.125
    FSUB F1, F0, F1
    MOV.F F3, #0.5
    FSUB F0, F0, F4
    FMUL F1, F1, F2
    CMP.ltu R8, R5, #560
    FMUL F1, F1, F3
    FMUL F0, F0, F2
    CMP.ltu R4, R5, #900
    XOR R6, R4, #1
    FADD F0, F0, F1
    MOV R4, #2
    MOV.F F1, #13.0
    CMOV R4, R8, #1
    FADD F0, F0, F1
    ADD R6, R4, R6
    FCVTI R4, F0
    MAX16 R4, R4, R9
    XOR R4, R4, #32768
    SUB R4, R4, #32768
    CMP.ltu R7, R7, R4
    CMOV R4, R7, #23
    BR L3
L2:
    LD R8, [R4 + #6819840], @g
    MOV R6, #0
    SHL R4, R3, #1
    LD R4, [R4 + #6819968], @g
    ADD R4, R4, #13
    ADD R4, R4, R8
    CMP.lt R8, R4, #0
    CMOV R4, R8, #0
    CMP.ltu R7, R7, R4
    CMOV R4, R7, #23
L3:
    JOIN
    FCVTS F0, R3
    CMOV R5, R0, #170
    LDK F3, #22
    LDK F8, #24
    LDK F2, #16
    FCVTS F1, R2
    SHL R2, R4, #8
    FMA F0, F0, F2, #18
    FMAC F5, F1, #18
    LDK F2, #19
    LDK F4, #20
    FCVTS F1, R5
    FMUL F5, F5, F2
    SHL R0, R1, #4
    FSUB F3, F1, F3
    FRCP F7, F0
    MOV.F F1, #0.0078125
    ST [R0 + #6832140], R6, @g
    FMUL F3, F2, F3
    LDK F2, #21
    FMUL F3, F7, F3
    FMUL F6, F7, F5
    MOV.F F5, #-4096.0
    FSUB F3, F2, F3
    FCVTS F2, R2
    FMAI R3, F7, F8, #23
    FADD F4, F4, F6
    FADD F0, F0, F5
    FCVTI R2, F4
    ST [R0 + #6832142], R3, @g
    FCVTI R1, F3
    FMULI R4, F0, F1
    MAX16 R4, R4, R9
    SHL R1, R1, #16
    FCVTS F0, R2
    FCVTS F1, R3
    SHR R3, R1, #16
    ST.F [R0 + #6832134], F1, @g
    XOR R4, R4, #32768
    MOV R5, #62
    SUB R4, R4, #32768
    CMP.ltu R5, R5, R4
    CMOV R4, R5, #62
    ST.F [R0 + #6832130], F0, @g
    SHL R4, R4, #8
    FCVTS F1, R4
    FCVTS F0, R3
    ADD R1, R1, R2
    ST.F [R0 + #6832136], F2, @g
    ST.F [R0 + #6832138], F1, @g
    ST [R0 + #6832128], R1, @g
    ST.F [R0 + #6832132], F0, @g
    EXIT
