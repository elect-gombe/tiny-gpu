; shaders/demos/fractal.cpp: julia
; python3 tools/shc/shc.py shaders/demos/fractal.cpp -f julia -o syn/host/mcu/demos/julia.s
    SHL R0, R29, #2
    LDK R2, #25
    ADD R7, R0, R31
    LDK R3, #24
    SHL R1, R7, #1
    MOV R6, #0
    CMP.eq R0, R2, #0
    MOV R4, #0
    MOV R5, #0
    SUB R0, R6, R0
    ADD R8, R1, R3
    VOTE R0
    BRALL L2
    ADD R4, R2, R1
    ADD R2, R7, #1
    MOV R5, #319
    LD R3, [R4], @g
    LDK R1, #27
    ADD R0, R1, R4
    LD R0, [R0], @g
    MIN16 R5, R2, R5
    LDK R2, #26
    SUB R5, R5, R7
    MUL R2, R2, R5
    ADD R2, R2, R4
    ADD R1, R2, R1
    LD R1, [R1], @g
    XOR R1, R1, R3
    LD R2, [R2], @g
    XOR R0, R0, R3
    XOR R2, R2, R3
    LD R4, [R8], @g
    OR R0, R0, R2
    OR R0, R0, R1
    AND R0, R0, #65535
    CMP.eq R5, R0, #0
    SUB R0, R6, R5
    VOTE R0
    BRALL L9
L2:
    FCVTS F0, R7
    LDK F5, #20
    FMAC F7, F0, #17
    XOR R0, R5, #1
    LDK F4, #23
    FMAC F6, F7, #22
    MOV R1, #0
    MOV R9, #-64
L3:
    FMUL F1, F4, F4
    FMUL F0, F4, F7
    FMUL F2, F7, F7
    XOR R2, R0, #1
    ADD R3, R9, #64
    FSUB F3, F2, F1
    FADD F4, F6, F3
    FADD F2, F1, F2
    FMUL F3, F4, F4
    FMAC F0, F0, #19
    CMOV R3, R2, R1
    FMUL F1, F0, F0
    FMUL F0, F0, F4
    CMPF.le R1, F2, F5
    MUL R1, R1, R0
    FSUB F2, F3, F1
    FADD F1, F1, F3
    FADD F2, F6, F2
    FMUL F3, F2, F2
    FMAC F0, F0, #19
    CMPF.le R0, F1, F5
    FMUL F1, F0, F0
    FMUL F0, F0, F2
    MUL R0, R0, R1
    FSUB F2, F3, F1
    FADD F1, F1, F3
    FADD F2, F6, F2
    CMPF.le R2, F1, F5
    FMAC F1, F0, #19
    FMUL F3, F2, F2
    ADD R1, R1, R3
    FMUL F4, F1, F1
    MUL R2, R2, R0
    ADD R0, R0, R1
    FADD F0, F4, F3
    ADD R9, R9, #4
    ADD R1, R2, R0
    CMPF.le R0, F0, F5
    MUL R0, R0, R2
    MUL R2, R0, R9
    XOR R3, R0, #1
    CMP.eq R2, R2, #0
    ADD R1, R0, R1
    SUB R2, R6, R2
    VOTE R2
    BRALL L8
    FMUL F1, F1, F2
    FSUB F0, F3, F4
    FMAC F4, F1, #19
    FADD F7, F6, F0
L5:
    FMUL F2, F4, F7
    FMUL F0, F7, F7
    FMUL F1, F4, F4
    FMAC F3, F2, #19
    FSUB F0, F0, F1
    FADD F1, F6, F0
    FMUL F0, F1, F1
    FMUL F2, F3, F3
    FMUL F1, F1, F3
    FSUB F0, F0, F2
    FMAC F2, F1, #19
    FADD F0, F6, F0
    FMUL F1, F0, F2
    FMUL F0, F0, F0
    FMUL F2, F2, F2
    FMAC F1, F1, #19
    FSUB F0, F0, F2
    FADD F0, F6, F0
    FMUL F2, F0, F1
    FMUL F1, F1, F1
    FMUL F0, F0, F0
    FMAC F8, F2, #19
    FSUB F0, F0, F1
    FADD F1, F6, F0
    FMUL F2, F1, F1
    FMUL F3, F8, F8
    ADD R7, R9, #4
    FADD F0, F2, F3
    CMPF.le R2, F0, F5
    OR R2, R3, R2
    MUL R2, R2, R7
    VOTE R2
    BRALL L6
    BR L3
L6:
    FMUL F0, F1, F8
    FMAC F4, F0, #19
    FSUB F0, F2, F3
    FADD F0, F6, F0
    FMUL F2, F0, F4
    FMUL F0, F0, F0
    FMUL F3, F4, F4
    FMAC F2, F2, #19
    ADD R9, R9, #8
    FSUB F0, F0, F3
    FADD F0, F6, F0
    FMUL F3, F0, F2
    FMUL F2, F2, F2
    FMUL F0, F0, F0
    FMAC F4, F3, #19
    FSUB F0, F0, F2
    FADD F2, F6, F0
    FMUL F0, F2, F2
    FMUL F3, F4, F4
    FMUL F2, F2, F4
    FSUB F0, F0, F3
    FMAC F4, F2, #19
    FADD F7, F6, F0
    FMUL F0, F7, F7
    FMUL F2, F4, F4
    FADD F0, F0, F2
    CMPF.le R2, F0, F5
    OR R2, R3, R2
    MUL R2, R2, R9
    VOTE R2
    BRALL L5
    MOV.F F4, F8
    MOV.F F7, F1
    MOV R9, R7
    BR L3
L8:
    SHL R1, R1, #1
    LDK R0, #29
    ADD R0, R0, R1
    LD R2, [R0], @g
    LDK R0, #30
    LDK R3, #28
    XOR R6, R3, #-1
    XOR R1, R5, #1
    AND R3, R3, R4
    AND R2, R2, R6
    ADD R2, R2, R3
    ADD R0, R0, R8
    CMOV R4, R1, R2
    ST [R8], R4, @g
    ST [R0], R4, @g
L9:
    EXIT
