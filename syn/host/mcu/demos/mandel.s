; shaders/demos/fractal.cpp: mandel
; python3 tools/shc/shc.py shaders/demos/fractal.cpp -f mandel -o syn/host/mcu/demos/mandel.s
    MOV R5, #0
    MOV R4, #0
    LDK R2, #25
    SHL R1, R29, #2
    CMP.eq R0, R2, #0
    ADD R6, R1, R31
    SHL R1, R6, #1
    LDK R3, #24
    MOV R8, #0
    SUB R0, R5, R0
    ADD R7, R1, R3
    VOTE R0
    BRALL L2
    ADD R0, R2, R1
    LD R3, [R0], @g
    ADD R1, R6, #1
    LDK R2, #26
    MOV R4, #319
    MIN16 R4, R1, R4
    LDK R1, #27
    SUB R4, R4, R6
    MUL R2, R2, R4
    ADD R2, R2, R0
    ADD R0, R1, R0
    LD R0, [R0], @g
    ADD R1, R2, R1
    LD R2, [R2], @g
    LD R1, [R1], @g
    XOR R2, R2, R3
    XOR R0, R0, R3
    LD R4, [R7], @g
    XOR R1, R1, R3
    OR R0, R0, R2
    OR R0, R0, R1
    AND R0, R0, #65535
    CMP.eq R8, R0, #0
    SUB R0, R5, R8
    VOTE R0
    BRALL L9
L2:
    FCVTS F0, R6
    LDK F7, #23
    FMAC F8, F0, #17
    FMUL F0, F7, F7
    MOV.F F1, #-0.25
    FADD F2, F8, F1
    LDK F6, #20
    FMUL F1, F2, F2
    FMAC F5, F8, #22
    MOV.F F3, #1.0
    FADD F1, F0, F1
    FADD F3, F8, F3
    FADD F4, F2, F1
    MOV.F F2, #0.25
    FMUL F3, F3, F3
    FMUL F2, F0, F2
    FMUL F1, F1, F4
    MOV R10, #-128
    FADD F0, F0, F3
    CMPF.le R1, F1, F2
    CMPF.le R0, F0, #0.0625
    OR R0, R0, R1
    SHL R1, R0, #7
    OR R0, R8, R0
    XOR R0, R0, #1
L3:
    FMUL F3, F8, F8
    FMUL F1, F7, F8
    FMUL F0, F7, F7
    FMAC F2, F1, #19
    ADD R6, R10, #128
    FSUB F1, F3, F0
    FADD F0, F0, F3
    FADD F3, F5, F1
    XOR R9, R0, #1
    FMUL F1, F2, F3
    FMUL F2, F2, F2
    FMUL F3, F3, F3
    FMAC F1, F1, #19
    CMPF.le R3, F0, F6
    FSUB F0, F3, F2
    FADD F2, F2, F3
    FADD F0, F5, F0
    CMPF.le R2, F2, F6
    FMUL F3, F0, F0
    MUL R3, R3, R0
    FMUL F0, F1, F0
    FMUL F1, F1, F1
    MUL R0, R2, R3
    FSUB F2, F3, F1
    FADD F1, F1, F3
    FADD F2, F5, F2
    CMPF.le R2, F1, F6
    FMAC F1, F0, #19
    CMOV R6, R9, R1
    FMUL F3, F2, F2
    ADD R1, R3, R6
    FMUL F4, F1, F1
    MUL R2, R2, R0
    ADD R0, R0, R1
    FADD F0, F4, F3
    ADD R1, R2, R0
    CMPF.le R0, F0, F6
    ADD R10, R10, #4
    MUL R0, R0, R2
    ADD R1, R0, R1
    MUL R2, R0, R10
    XOR R3, R0, #1
    CMP.eq R2, R2, #0
    SUB R2, R5, R2
    VOTE R2
    BRALL L8
    FMUL F1, F1, F2
    FSUB F0, F3, F4
    FMAC F7, F1, #19
    FADD F8, F5, F0
L5:
    FMUL F2, F7, F8
    FMUL F1, F7, F7
    FMUL F0, F8, F8
    FMAC F3, F2, #19
    FSUB F0, F0, F1
    FADD F1, F5, F0
    FMUL F0, F1, F1
    FMUL F2, F3, F3
    FMUL F1, F1, F3
    FSUB F0, F0, F2
    FMAC F3, F1, #19
    FADD F1, F5, F0
    FMUL F0, F1, F1
    FMUL F2, F3, F3
    FMUL F1, F1, F3
    FSUB F0, F0, F2
    FMAC F1, F1, #19
    FADD F0, F5, F0
    FMUL F2, F0, F1
    FMUL F1, F1, F1
    FMUL F0, F0, F0
    FMAC F9, F2, #19
    FSUB F0, F0, F1
    FADD F1, F5, F0
    FMUL F2, F1, F1
    FMUL F3, F9, F9
    ADD R6, R10, #4
    FADD F0, F2, F3
    CMPF.le R2, F0, F6
    OR R2, R3, R2
    MUL R2, R2, R6
    VOTE R2
    BRALL L6
    BR L3
L6:
    FMUL F0, F1, F9
    FMAC F4, F0, #19
    FSUB F0, F2, F3
    FADD F2, F5, F0
    FMUL F0, F2, F2
    FMUL F3, F2, F4
    FMUL F2, F4, F4
    FMAC F3, F3, #19
    FSUB F0, F0, F2
    FADD F0, F5, F0
    ADD R10, R10, #8
    FMUL F2, F0, F3
    FMUL F0, F0, F0
    FMUL F3, F3, F3
    FMAC F2, F2, #19
    FSUB F0, F0, F3
    FADD F0, F5, F0
    FMUL F3, F0, F2
    FMUL F0, F0, F0
    FMUL F2, F2, F2
    FMAC F7, F3, #19
    FSUB F0, F0, F2
    FADD F8, F5, F0
    FMUL F0, F8, F8
    FMUL F2, F7, F7
    FADD F0, F0, F2
    CMPF.le R2, F0, F6
    OR R2, R3, R2
    MUL R2, R2, R10
    VOTE R2
    BRALL L5
    MOV.F F7, F9
    MOV.F F8, F1
    MOV R10, R6
    BR L3
L8:
    SHL R1, R1, #1
    LDK R0, #29
    ADD R0, R0, R1
    LD R2, [R0], @g
    LDK R0, #30
    ADD R0, R0, R7
    LDK R3, #28
    XOR R5, R3, #-1
    XOR R1, R8, #1
    AND R3, R3, R4
    AND R2, R2, R5
    ADD R2, R2, R3
    CMOV R4, R1, R2
    ST [R7], R4, @g
    ST [R0], R4, @g
L9:
    EXIT
