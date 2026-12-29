; shaders/demos/waves.cpp: waves_vs
; python3 tools/shc/shc.py shaders/demos/waves.cpp -f waves_vs -o syn/host/mcu/demos/waves_vs.s
    SHL R0, R29, #2
    ADD R2, R0, R31
    SHR R3, R2, #5
    AND R14, R2, #31
    SHL R1, R14, #1
    FCVTS F0, R14
    SHL R0, R3, #1
    LD R0, [R0 + #6815808], @g
    MOV.F F1, #-27.0
    MOV.F F16, #7680.0
    FADD F0, F0, F0
    MOV.F F10, #-0.0
    LDK F4, #20
    MOV.F F2, #150.0
    LD R1, [R1 + #6815744], @g
    MOV.F F3, #-25.0
    LDK F5, #19
    FADD F0, F0, F1
    FCVTS F1, R3
    FMUL F0, F0, F2
    FADD F1, F1, F1
    FADD F1, F1, F3
    ADD R0, R0, R1
    FMUL F6, F1, F2
    FMA F2, F6, F10, #17
    MOV.F F1, #0.0078125
    FMA F3, F0, F10, #18
    MOV.F F13, #0.0
    MOV.F F11, #-0.5
    FSUB F3, F2, F3
    FCVTS F2, R0
    FMA F6, F6, F10, #18
    FMUL F1, F2, F1
    FMA F0, F0, F6, #17
    FADD F1, F1, F4
    FMA F4, F1, F10, #22
    LDK F6, #27
    FADD F5, F3, F5
    FMA F3, F5, F10, #21
    LDK R1, #28
    FMA F7, F5, F10, #22
    LDK F5, #25
    FMA F1, F1, F7, #21
    FSUB F14, F3, F4
    FMA F1, F1, F10, #23
    MOV.F F4, #0.001953125
    MOV.F F3, #90.0
    FMUL F2, F2, F4
    FMA F0, F0, F10, #23
    ADD R3, R1, R2
    FADD F2, F2, F3
    FRCP F3, F14
    FMUL F4, F0, F3
    LDK F0, #24
    CMP.lt R1, R0, #12001
    FMA F2, F2, F10, #23
    FMUL F7, F1, F3
    MOV.F F1, #0.5
    FMA F9, F3, F6, #26
    MOV R0, #24576
    MOV.F F6, #-0.8671875
    FSUB F15, F5, F7
    FADD F0, F0, F4
    SHL R8, R3, #6
    FMUL F8, F2, F3
    MOV.F F7, #20.0
    ST.F [R8 + #6946816], F9, @g
    FMA F5, F8, F10, #16
    CMOV R0, R1, #8192
    FMUL F1, F5, F1
    ST.F [R8 + #6946826], F13, @g
    FADD F12, F1, F0
    FADD F10, F0, F5
    FMUL F1, F5, F11
    FCVTI R1, F9
    FSUB F11, F0, F5
    ST.F [R8 + #6946830], F13, @g
    ST.F [R8 + #6946818], F13, @g
    FCVTS F2, R0
    FADD F4, F1, F0
    FCVTI R2, F15
    FSUB F3, F0, F8
    FRCP F1, F8
    MOV R13, #0
    MOV R10, #16368
    FCVTI R11, F12
    FCVTI R0, F11
    FCVTI R5, F10
    FMUL F6, F5, F6
    ST.F [R8 + #6946860], F13, @g
    FMA F5, F16, F2, #16
    SHL R4, R2, #16
    FMUL F2, F1, F16
    MOV.F F1, #8192.0
    ST.F [R8 + #6946850], F9, @g
    ADD R2, R4, R0
    ST.F [R8 + #6946832], F2, @g
    FADD F6, F6, F15
    FCVTI R0, F6
    ST.F [R8 + #6946858], F2, @g
    SHL R12, R0, #16
    ST.F [R8 + #6946862], F1, @g
    FCVTI R0, F4
    ST.F [R8 + #6946828], F1, @g
    ADD R9, R4, R5
    SHL R7, R3, #1
    ST.F [R8 + #6946866], F2, @g
    ST.F [R8 + #6946864], F13, @g
    ADD R0, R12, R0
    ADD R1, R1, #65534
    AND R1, R1, #65535
    ADD R1, R1, #-1073741824
    ST [R8 + #6946848], R2, @g
    ST [R8 + #6946840], R1, @g
    MOV.F F1, #8.0
    FADD F6, F8, F0
    CMPF.lt R3, F3, #10240.0
    FADD F0, F8, F15
    ST [R8 + #6946846], R0, @g
    CMPF.lt R0, F1, F6
    CMPF.lt R1, F1, F0
    AND R4, R0, R1
    MOV.F F4, #1024.0
    FSUB F1, F15, F8
    CMPF.lt R1, F7, F8
    ST.F [R8 + #6946854], F13, @g
    FCVTI R0, F6
    CMPF.lt R2, F1, #7680.0
    AND R3, R3, R4
    AND R2, R2, R3
    AND R6, R1, R2
    ST.F [R8 + #6946856], F5, @g
    ST.F [R8 + #6946822], F5, @g
    CMPF.lt R5, F4, F14
    ST.F [R8 + #6946852], F13, @g
    FCVTI R2, F3
    ST.F [R8 + #6946824], F2, @g
    CMP.ltu R1, R14, #28
    FCVTI R3, F1
    FCVTI R4, F0
    MIN16 R0, R0, R10
    AND R6, R5, R6
    MAX16 R2, R2, R13
    MAX16 R5, R3, R13
    ADD R3, R12, R11
    AND R5, R5, #64512
    MIN16 R4, R4, R10
    SHR R2, R2, #6
    SHL R4, R4, #16
    AND R1, R1, R6
    SHL R0, R0, #10
    ADD R0, R0, #67100672
    AND R6, R0, #66060288
    MOV R0, #-2147450881
    ADD R4, R4, #-524288
    AND R4, R4, #-67108864
    AND R2, R2, #1008
    ADD R2, R2, R6
    ST [R8 + #6946842], R9, @g
    ST.F [R8 + #6946820], F13, @g
    ADD R2, R2, R5
    ADD R2, R2, R4
    ST [R8 + #6946844], R3, @g
    CMOV R0, R1, R2
    ST [R7 + #7225344], R0, @g
    EXIT
