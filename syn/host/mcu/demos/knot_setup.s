; shaders/demos/knot.cpp: knot_setup
; python3 tools/shc/shc.py shaders/demos/knot.cpp -f knot_setup -o syn/host/mcu/demos/knot_setup.s
    SHL R0, R29, #2
    LDK R2, #16
    LDK R5, #17
    LDK R1, #19
    ADD R0, R0, R31
    ADD R9, R0, R1
    SHR R4, R9, R2
    LDK R1, #18
    AND R3, R5, R9
    ADD R0, R4, #1
    AND R0, R0, R1
    ADD R1, R3, #1
    AND R1, R1, R5
    SHL R6, R4, R2
    ADD R4, R6, R3
    SHL R5, R4, #4
    SHL R0, R0, R2
    LD.F F5, [R5 + #6881282], @g
    LD R4, [R5 + #6881292], @g
    ADD R2, R0, R1
    ADD R0, R0, R3
    LD.F F7, [R5 + #6881286], @g
    SHL R3, R0, #4
    LD.F F3, [R5 + #6881284], @g
    LD R0, [R3 + #6881292], @g
    LD.F F20, [R5 + #6881288], @g
    SHL R2, R2, #4
    ADD R1, R1, R6
    LD.F F12, [R5 + #6881290], @g
    LD.F F4, [R2 + #6881282], @g
    SHL R1, R1, #4
    LD R11, [R2 + #6881294], @g
    LD.F F0, [R2 + #6881284], @g
    LD R17, [R3 + #6881294], @g
    LD.F F6, [R2 + #6881290], @g
    LD.F F9, [R2 + #6881288], @g
    FSUB F13, F0, F3
    LD.F F0, [R3 + #6881282], @g
    LD R7, [R2 + #6881292], @g
    LD.F F1, [R3 + #6881286], @g
    FSUB F23, F0, F5
    LD.F F2, [R1 + #6881282], @g
    LD.F F0, [R3 + #6881284], @g
    LD.F F8, [R1 + #6881284], @g
    FSUB F6, F6, F12
    AND R4, R0, R4
    LD.F F14, [R2 + #6881286], @g
    FSUB F4, F4, F5
    FSUB F1, F1, F7
    LD.F F27, [R3 + #6881288], @g
    FSUB F16, F8, F3
    LD R0, [R5 + #6881294], @g
    LD R6, [R1 + #6881292], @g
    AND R4, R4, R7
    FMUL F8, F23, F13
    FSUB F11, F9, F20
    FSUB F10, F2, F5
    FMUL F2, F4, F16
    FMUL F5, F13, F10
    FSUB F15, F0, F3
    FMUL F17, F11, F16
    SHL R8, R9, #6
    AND R4, R4, R6
    LD.F F0, [R1 + #6881290], @g
    LD.F F3, [R1 + #6881288], @g
    FMUL F9, F15, F4
    FSUB F9, F8, F9
    LD R10, [R3 + #6881280], @g
    FSUB F19, F2, F5
    FRCP F21, F9
    LD.F F29, [R1 + #6881286], @g
    FSUB F18, F14, F7
    FSUB F14, F0, F12
    LD R5, [R5 + #6881280], @g
    FMUL F31, F19, F19
    LD.F F0, [R3 + #6881290], @g
    FMUL F25, F23, F6
    FMUL F5, F1, F13
    FSUB F2, F0, F12
    FMUL F0, F9, F9
    CMPF.lt R13, F0, #65535.0
    ADD R3, R8, #6950912
    FMUL F22, F15, F6
    FRCP F8, F19
    ADD R21, R8, #6950946
    FMUL F26, F2, F4
    LD R7, [R2 + #6881280], @g
    LD R14, [R1 + #6881280], @g
    MOV R2, R3
    FMUL F24, F15, F11
    FSUB F27, F27, F20
    CMP.eq R12, R4, #0
    LD R1, [R1 + #6881294], @g
    CMOV R2, R13, R21
    FMUL F0, F15, F18
    FSUB F30, F5, F0
    CMOV R21, R13, R3
    FMUL F0, F23, F18
    FMUL F1, F1, F4
    ST.F [R2], F7, @g
    FSUB F0, F0, F1
    FMUL F28, F27, F4
    MOV.F F1, #0.0
    FADD F5, F20, F1
    FMUL F15, F2, F13
    FMUL F2, F0, F21
    CMPF.lt R15, F31, #65535.0
    FMUL F0, F23, F11
    FMUL F1, F30, F21
    ST.F [R2 + #4], F2, @g
    FSUB F23, F29, F7
    ST.F [R2 + #2], F1, @g
    FSUB F0, F0, F28
    FMUL F1, F27, F13
    FSUB F1, F1, F24
    FMUL F2, F21, F1
    FMUL F24, F18, F10
    FMUL F0, F21, F0
    ST.F [R2 + #6], F5, @g
    FSUB F20, F3, F20
    FSUB F1, F25, F26
    ST.F [R2 + #10], F0, @g
    ST.F [R2 + #12], F12, @g
    FMUL F0, F4, F23
    ST.F [R2 + #8], F2, @g
    FMUL F1, F21, F1
    FSUB F2, F15, F22
    FMUL F15, F13, F23
    FMUL F3, F21, F2
    MAX16 R16, R5, R10
    FMUL F2, F13, F20
    ST.F [R2 + #14], F3, @g
    SHR R3, R5, #16
    FSUB F0, F0, F24
    ST.F [R2 + #16], F1, @g
    CMPF.lt R19, F19, #0.0
    FMUL F1, F0, F8
    ST.F [R21 + #6], F5, @g
    FMUL F0, F18, F16
    FSUB F5, F17, F2
    ST.F [R21 + #4], F1, @g
    MIN16 R0, R0, R17
    FMUL F2, F4, F14
    MOV R20, R14
    FMUL F1, F4, F20
    SHR R4, R7, #16
    FMUL F4, F6, F10
    ST.F [R21 + #12], F12, @g
    FMUL F3, F6, F16
    FMUL F6, F13, F14
    FMUL F5, F8, F5
    FSUB F3, F3, F6
    FMUL F3, F8, F3
    ST.F [R21 + #8], F5, @g
    MIN16 R0, R0, R11
    MIN16 R0, R0, R1
    FSUB F2, F2, F4
    FMUL F4, F11, F10
    ADD R0, R0, #65534
    FSUB F1, F1, F4
    ST.F [R21 + #14], F3, @g
    FMUL F1, F8, F1
    FMUL F2, F8, F2
    MOV R6, R10
    OR R1, R15, R13
    ST.F [R21 + #16], F2, @g
    CMOV R6, R13, R7
    CMPF.lt R22, F9, #0.0
    MOV R11, #0
    MIN16 R2, R5, R10
    CMOV R20, R1, R5
    SHR R17, R14, #16
    CMOV R22, R13, R19
    ST.F [R21], F7, @g
    MAX16 R16, R16, R7
    ST.F [R21 + #10], F1, @g
    FSUB F0, F0, F15
    XOR R1, R1, #-1
    SHR R10, R10, #16
    MIN16 R2, R2, R7
    AND R0, R0, #65535
    MIN16 R18, R2, R14
    CMOV R7, R13, R14
    AND R2, R1, R19
    MAX16 R19, R3, R10
    FMUL F0, F0, F8
    ST.F [R21 + #2], F0, @g
    SHL R1, R22, #31
    SHL R2, R2, #30
    ADD R0, R0, R1
    ST [R8 + #6950944], R20, @g
    AND R1, R18, #65535
    ADD R0, R0, R2
    MAX16 R14, R16, R14
    AND R2, R14, #65535
    MIN16 R3, R3, R10
    MIN16 R3, R3, R4
    XOR R2, R2, #32768
    MIN16 R10, R3, R17
    XOR R1, R1, #32768
    SUB R16, R1, #32768
    ST [R8 + #6950936], R0, @g
    MAX16 R18, R18, R11
    XOR R0, R10, #32768
    MAX16 R1, R19, R4
    SUB R4, R2, #32768
    ST [R8 + #6950940], R6, @g
    MAX16 R1, R1, R17
    XOR R3, R1, #32768
    MOV R2, #16368
    SUB R3, R3, #32768
    SUB R0, R0, #32768
    CMP.lt R4, R4, #9
    ST [R8 + #6950938], R5, @g
    MIN16 R1, R1, R2
    CMP.lt R0, R0, #7680
    CMP.lt R3, R3, #9
    OR R3, R3, R4
    XOR R6, R3, #1
    SHR R4, R18, #6
    SHL R3, R1, #16
    CMP.lt R5, R16, #10240
    AND R1, R15, R13
    MIN16 R2, R14, R2
    AND R5, R5, R6
    AND R0, R0, R5
    SHL R2, R2, #10
    AND R0, R0, R12
    XOR R1, R1, #1
    MAX16 R5, R10, R11
    AND R6, R5, #64512
    ADD R2, R2, #67100672
    ADD R3, R3, #-524288
    AND R3, R3, #-67108864
    AND R5, R4, #1008
    AND R4, R2, #66060288
    AND R2, R0, R1
    MOV R1, #-2147450881
    SHL R0, R9, #1
    ADD R3, R3, R6
    ADD R3, R3, R5
    ST [R8 + #6950942], R7, @g
    ADD R3, R3, R4
    CMOV R1, R2, R3
    ST [R0 + #7225472], R1, @g
    EXIT
