; shaders/demos/terrain.cpp: terrain_setup
; python3 tools/shc/shc.py shaders/demos/terrain.cpp -f terrain_setup -o syn/host/mcu/demos/terrain_setup.s
    SHL R0, R29, #2
    ADD R14, R0, R31
    SHL R1, R14, #4
    LD.F F2, [R1 + #6832644], @g
    LD.F F9, [R1 + #6832130], @g
    LD R3, [R1 + #6832156], @g
    LD R0, [R1 + #6832140], @g
    CMP.lt R2, R0, R3
    LD R6, [R1 + #6832668], @g
    LD.F F7, [R1 + #6832642], @g
    LD.F F14, [R1 + #6832134], @g
    CMOV R0, R2, R3
    CMP.lt R4, R0, R6
    LD.F F0, [R1 + #6832150], @g
    AND R2, R14, #31
    LD R5, [R1 + #6832652], @g
    LD.F F3, [R1 + #6832658], @g
    LD.F F8, [R1 + #6832646], @g
    LD.F F4, [R1 + #6832132], @g
    FSUB F0, F0, F14
    LD R3, [R1 + #6832656], @g
    CMOV R0, R4, R6
    LD.F F1, [R1 + #6832148], @g
    CMP.eq R2, R2, #31
    CMP.lt R4, R0, R5
    LD R12, [R1 + #6832158], @g
    LD R9, [R1 + #6832142], @g
    LD.F F5, [R1 + #6832146], @g
    CMOV R0, R4, R5
    FSUB F27, F5, F9
    SHL R0, R0, #13
    LD R11, [R1 + #6832128], @g
    LD.F F15, [R1 + #6832664], @g
    LD.F F6, [R1 + #6832662], @g
    LD.F F11, [R1 + #6832666], @g
    FSUB F25, F1, F4
    LD.F F1, [R1 + #6832660], @g
    FSUB F13, F3, F9
    LD.F F3, [R1 + #6832154], @g
    AND R0, R0, #24576
    FMUL F5, F25, F13
    FSUB F6, F6, F14
    LD R20, [R1 + #6832654], @g
    FSUB F19, F7, F9
    FMUL F16, F25, F6
    FSUB F23, F1, F4
    LD.F F7, [R1 + #6832136], @g
    FMUL F1, F27, F23
    FSUB F4, F2, F4
    FMUL F2, F13, F4
    XOR R10, R2, #1
    FMUL F12, F0, F13
    FSUB F17, F8, F14
    FMUL F0, F0, F23
    LD R16, [R1 + #6832144], @g
    FSUB F26, F1, F5
    FMUL F1, F27, F6
    ADD R4, R0, #1024
    LD.F F9, [R1 + #6832138], @g
    FSUB F28, F3, F9
    FMUL F3, F26, F26
    SHL R7, R14, #6
    CMPF.lt R13, F3, #65535.0
    FMUL F5, F23, F19
    LD R19, [R1 + #6832640], @g
    LD.F F21, [R1 + #6832152], @g
    FMUL F3, F6, F4
    FSUB F10, F2, F5
    FRCP F20, F26
    FSUB F0, F0, F16
    ADD R8, R7, #6946850
    LD.F F24, [R1 + #6832650], @g
    FSUB F29, F1, F12
    FSUB F18, F11, F9
    LD.F F16, [R1 + #6832648], @g
    ADD R2, R7, #6946816
    MOV R0, R2
    CMOV R0, R13, R8
    FMUL F5, F10, F10
    FCVTS F12, R4
    FMUL F22, F0, F20
    FMUL F1, F23, F17
    CMOV R8, R13, R2
    FRCP F8, F10
    FMUL F11, F28, F23
    FSUB F0, F21, F7
    LD R15, [R1 + #6832670], @g
    FSUB F21, F15, F7
    FSUB F15, F3, F1
    FMUL F1, F0, F13
    FMUL F3, F25, F21
    FMUL F2, F0, F23
    FMUL F0, F27, F21
    FSUB F30, F2, F3
    FSUB F0, F0, F1
    FMUL F29, F29, F20
    FMUL F3, F20, F0
    CMPF.lt R17, F26, #0.0
    FMUL F2, F28, F13
    MIN16 R1, R11, R16
    FMUL F0, F20, F30
    SHL R6, R14, #1
    FMUL F1, F27, F18
    ST.F [R0 + #10], F3, @g
    FSUB F3, F1, F2
    ST.F [R0 + #4], F29, @g
    MOV R5, R19
    FADD F12, F7, F12
    FMUL F1, F25, F18
    FSUB F2, F24, F9
    ST.F [R0 + #8], F0, @g
    FSUB F0, F16, F7
    ST.F [R0 + #12], F9, @g
    FSUB F1, F11, F1
    FMUL F16, F13, F2
    FMUL F7, F23, F2
    FMUL F11, F18, F19
    FMUL F2, F20, F1
    CMPF.lt R18, F5, #65535.0
    FMUL F6, F6, F19
    FMUL F5, F23, F0
    ST.F [R0 + #2], F22, @g
    ST.F [R0], F14, @g
    FMUL F1, F21, F4
    ST.F [R0 + #6], F12, @g
    MIN16 R2, R1, R3
    FMUL F0, F13, F0
    ST.F [R0 + #14], F2, @g
    FMUL F2, F21, F19
    OR R1, R18, R13
    FMUL F3, F20, F3
    ST.F [R0 + #16], F3, @g
    FSUB F2, F0, F2
    MIN16 R0, R9, R12
    FMUL F0, F18, F4
    MAX16 R12, R11, R16
    FMUL F3, F13, F17
    ST.F [R8], F14, @g
    FMUL F2, F8, F2
    MIN16 R14, R2, R19
    FMUL F4, F15, F8
    AND R2, R14, #65535
    XOR R4, R2, #32768
    FSUB F3, F3, F6
    FSUB F1, F1, F5
    FSUB F0, F0, F7
    FMUL F1, F8, F1
    ST.F [R8 + #2], F4, @g
    CMPF.lt R2, F10, #0.0
    FMUL F3, F3, F8
    MOV R9, #0
    FMUL F0, F8, F0
    CMOV R5, R1, R11
    XOR R1, R1, #-1
    ST.F [R8 + #4], F3, @g
    ST.F [R8 + #10], F2, @g
    ST.F [R8 + #8], F1, @g
    CMOV R17, R13, R2
    MIN16 R0, R0, R15
    AND R15, R1, R2
    SHR R22, R16, #16
    ST.F [R8 + #12], F9, @g
    ST.F [R8 + #14], F0, @g
    FSUB F0, F16, F11
    FMUL F0, F8, F0
    ST.F [R8 + #16], F0, @g
    ST.F [R8 + #6], F12, @g
    MOV R8, R3
    CMOV R16, R13, R3
    MIN16 R0, R0, R20
    ADD R0, R0, #65534
    SHL R2, R17, #31
    AND R1, R0, #65535
    SHR R17, R11, #16
    SHR R21, R3, #16
    MAX16 R0, R12, R3
    ADD R1, R1, R2
    MAX16 R2, R0, R19
    SHL R3, R15, #30
    SUB R15, R4, #32768
    AND R0, R2, #65535
    MOV R12, #16368
    XOR R4, R0, #32768
    MIN16 R0, R17, R22
    MIN16 R0, R0, R21
    SUB R20, R4, #32768
    ST [R7 + #6946848], R5, @g
    ADD R5, R1, R3
    SHR R1, R19, #16
    MIN16 R3, R2, R12
    MIN16 R4, R0, R1
    XOR R2, R4, #32768
    MAX16 R0, R17, R22
    MAX16 R0, R0, R21
    SUB R17, R2, #32768
    MAX16 R0, R0, R1
    MAX16 R14, R14, R9
    XOR R1, R0, #32768
    SUB R1, R1, #32768
    CMOV R8, R13, R19
    CMP.lt R2, R20, #9
    AND R13, R18, R13
    CMP.lt R1, R1, #9
    MIN16 R0, R0, R12
    ST [R7 + #6946844], R16, @g
    OR R1, R1, R2
    XOR R2, R1, #1
    CMP.lt R1, R15, #10240
    AND R2, R1, R2
    SHL R0, R0, #16
    SHL R3, R3, #10
    CMP.lt R1, R17, #7680
    ST [R7 + #6946842], R11, @g
    AND R1, R1, R2
    AND R1, R10, R1
    MAX16 R4, R4, R9
    ADD R0, R0, #-524288
    SHR R2, R14, #6
    AND R2, R2, #1008
    AND R4, R4, #64512
    ST [R7 + #6946840], R5, @g
    ST [R7 + #6946846], R8, @g
    XOR R5, R13, #1
    AND R1, R1, R5
    ADD R3, R3, #67100672
    AND R0, R0, #-67108864
    ADD R0, R0, R4
    AND R3, R3, #66060288
    ADD R2, R0, R2
    MOV R0, #-2147450881
    ADD R2, R2, R3
    CMOV R0, R1, R2
    ST [R6 + #7225344], R0, @g
    EXIT
