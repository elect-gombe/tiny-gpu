; shaders/demos/model.cpp: model_setup
; python3 tools/shc/shc.py shaders/demos/model.cpp -f model_setup -o syn/host/mcu/demos/model_setup.s
    LDK R1, #19
    SHL R0, R29, #2
    ADD R0, R0, R31
    ADD R7, R0, R1
    SHL R1, R7, #2
    LD R0, [R1 + #5767170], @g
    LD R2, [R1 + #5767168], @g
    SHL R1, R2, #4
    AND R1, R1, #524272
    LD.F F7, [R1 + #5898250], @g
    SHL R4, R0, #4
    SHR R3, R2, #12
    SHL R8, R7, #6
    AND R3, R3, #1048560
    LD.F F4, [R3 + #5898242], @g
    AND R6, R4, #1048560
    LD R4, [R3 + #5898240], @g
    LDK F6, #20
    LD.F F0, [R6 + #5898248], @g
    LD R16, [R1 + #5898254], @g
    LD R21, [R3 + #5898254], @g
    LD.F F20, [R1 + #5898248], @g
    SHR R0, R0, #12
    LD.F F12, [R3 + #5898248], @g
    LD.F F22, [R3 + #5898250], @g
    SHR R2, R2, #15
    LD.F F2, [R6 + #5898242], @g
    LD.F F10, [R6 + #5898250], @g
    FSUB F13, F0, F20
    LD.F F8, [R6 + #5898244], @g
    AND R0, R0, #1048560
    LD.F F1, [R1 + #5898244], @g
    LD.F F5, [R3 + #5898246], @g
    LD.F F3, [R1 + #5898242], @g
    LD R15, [R0 + #5898240], @g
    LD.F F9, [R3 + #5898244], @g
    LD.F F14, [R0 + #5898248], @g
    LD.F F11, [R0 + #5898242], @g
    LD.F F15, [R1 + #5898246], @g
    LD.F F0, [R0 + #5898244], @g
    FSUB F18, F12, F20
    LD.F F21, [R0 + #5898246], @g
    FSUB F12, F11, F3
    FSUB F11, F9, F1
    FSUB F17, F8, F1
    FSUB F27, F4, F3
    FSUB F8, F2, F3
    FMUL F3, F17, F12
    ADD R10, R8, #6422528
    FSUB F16, F0, F1
    FMUL F0, F27, F17
    FMUL F1, F27, F13
    LD.F F19, [R6 + #5898246], @g
    FMUL F4, F11, F8
    LD R13, [R0 + #5898254], @g
    FMUL F2, F8, F16
    FSUB F9, F0, F4
    FMUL F0, F9, F9
    FSUB F14, F14, F20
    FSUB F25, F21, F15
    FMUL F4, F18, F17
    FSUB F21, F2, F3
    FSUB F30, F22, F7
    LD.F F3, [R0 + #5898250], @g
    ADD R22, R8, #6422562
    CMPF.lt R0, F0, #255.0
    FSUB F0, F5, F15
    FRCP F5, F9
    XOR R3, R2, #1
    FMUL F2, F9, F6
    LD R12, [R1 + #5898240], @g
    CMPF.lt R1, F2, #0.0
    FMUL F2, F21, F21
    FMUL F31, F18, F8
    AND R5, R3, R1
    MAX16 R1, R12, R4
    FSUB F26, F19, F15
    LD R11, [R6 + #5898254], @g
    FMUL F19, F0, F8
    CMPF.lt R2, F2, #255.0
    LD R6, [R6 + #5898240], @g
    FMUL F22, F27, F26
    FMUL F0, F0, F17
    FSUB F18, F3, F7
    OR R5, R0, R5
    FMUL F3, F21, F6
    FMUL F23, F17, F25
    MOV R0, R10
    CMOV R0, R5, R22
    FMUL F6, F11, F26
    FMUL F2, F13, F16
    FSUB F0, F0, F6
    FMUL F28, F0, F5
    FSUB F0, F22, F19
    CMPF.lt R9, F3, #0.0
    MOV R14, R6
    FMUL F3, F30, F8
    FMUL F24, F11, F13
    AND R3, R3, R9
    FSUB F19, F10, F7
    CMPF.lt R19, F9, #0.0
    FRCP F9, F21
    ST.F [R0], F15, @g
    FMUL F6, F0, F5
    FMUL F22, F17, F14
    OR R17, R2, R3
    FMUL F10, F8, F18
    FMUL F29, F11, F19
    FMUL F11, F19, F12
    FSUB F1, F1, F31
    FMUL F0, F30, F17
    CMPF.lt R18, F21, #0.0
    FMUL F21, F26, F12
    ST.F [R0 + #2], F28, @g
    FMUL F1, F5, F1
    CMOV R22, R5, R10
    ST.F [R0 + #10], F1, @g
    FSUB F0, F0, F29
    FMUL F26, F26, F16
    MOV.F F1, #0.0
    FMUL F0, F5, F0
    ST.F [R0 + #14], F0, @g
    FMUL F0, F27, F19
    FMUL F25, F8, F25
    MAX16 R1, R1, R6
    FSUB F22, F2, F22
    FADD F20, F20, F1
    ST.F [R0 + #6], F20, @g
    OR R2, R5, R17
    FSUB F0, F0, F3
    FSUB F1, F4, F24
    FMUL F1, F5, F1
    FSUB F2, F26, F23
    MOV R9, R15
    MAX16 R10, R1, R15
    FMUL F0, F5, F0
    FMUL F5, F2, F9
    ST.F [R0 + #8], F1, @g
    ST.F [R0 + #12], F7, @g
    ST.F [R0 + #4], F6, @g
    ST.F [R0 + #16], F0, @g
    FSUB F0, F25, F21
    FMUL F0, F0, F9
    ST.F [R22 + #12], F7, @g
    FMUL F1, F19, F16
    FMUL F2, F17, F18
    AND R0, R10, #65535
    FSUB F1, F1, F2
    FMUL F2, F9, F22
    ST.F [R22], F15, @g
    FMUL F3, F9, F1
    FMUL F1, F8, F14
    ST.F [R22 + #6], F20, @g
    FMUL F4, F13, F12
    XOR R0, R0, #32768
    ST.F [R22 + #2], F5, @g
    SUB R3, R0, #32768
    MIN16 R0, R12, R4
    FSUB F1, F1, F4
    ST.F [R22 + #8], F2, @g
    FSUB F2, F10, F11
    MOV R20, R4
    CMOV R20, R5, R6
    ST.F [R22 + #14], F3, @g
    MIN16 R1, R16, R21
    FMUL F2, F9, F2
    FMUL F1, F9, F1
    XOR R21, R2, #-1
    MOV R16, #0
    MIN16 R1, R1, R11
    CMOV R9, R2, R12
    CMOV R14, R5, R15
    ST.F [R22 + #16], F2, @g
    ST.F [R22 + #10], F1, @g
    ST.F [R22 + #4], F0, @g
    CMOV R19, R5, R18
    MIN16 R0, R0, R6
    MIN16 R1, R1, R13
    ADD R2, R1, #65534
    SHR R13, R15, #16
    SHL R1, R19, #31
    AND R2, R2, #65535
    CMP.lt R11, R3, #9
    ADD R3, R1, R2
    AND R1, R21, R18
    ST [R8 + #6422558], R14, @g
    ST [R8 + #6422556], R20, @g
    MIN16 R14, R0, R15
    SHR R0, R12, #16
    SHL R1, R1, #30
    SHR R2, R6, #16
    ADD R3, R1, R3
    MOV R6, #-2147450881
    SHR R4, R4, #16
    AND R1, R14, #65535
    ST [R8 + #6422552], R3, @g
    MIN16 R3, R0, R4
    XOR R1, R1, #32768
    SUB R1, R1, #32768
    MAX16 R0, R0, R4
    MIN16 R3, R3, R2
    MOV R15, #16368
    MIN16 R4, R3, R13
    AND R5, R5, R17
    MAX16 R0, R0, R2
    MAX16 R0, R0, R13
    MAX16 R3, R14, R16
    CMP.lt R14, R1, #10240
    XOR R1, R4, #32768
    XOR R2, R0, #32768
    XOR R13, R5, #1
    ST [R8 + #6422554], R12, @g
    MAX16 R4, R4, R16
    SHR R12, R3, #6
    SUB R2, R2, #32768
    MIN16 R0, R0, R15
    CMP.lt R2, R2, #9
    SUB R1, R1, #32768
    OR R2, R2, R11
    XOR R3, R2, #1
    MIN16 R2, R10, R15
    ST [R8 + #6422560], R9, @g
    SHL R0, R0, #16
    AND R5, R4, #64512
    CMP.lt R1, R1, #7680
    SHL R2, R2, #10
    ADD R0, R0, #-524288
    ADD R2, R2, #67100672
    AND R3, R14, R3
    AND R1, R1, R3
    AND R1, R1, R13
    AND R3, R2, #66060288
    AND R2, R0, #-67108864
    AND R4, R12, #1008
    SHL R0, R7, #1
    ADD R2, R2, R5
    ADD R2, R2, R4
    ADD R2, R2, R3
    CMOV R6, R1, R2
    ST [R0 + #6324224], R6, @g
    EXIT
