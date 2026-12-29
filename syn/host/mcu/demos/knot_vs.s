; shaders/demos/knot.cpp: knot_vs
; python3 tools/shc/shc.py shaders/demos/knot.cpp -f knot_vs -o syn/host/mcu/demos/knot_vs.s
    LDK R1, #31
    SHL R0, R29, #2
    LDK F5, #25
    ADD R0, R0, R31
    ADD R0, R0, R1
    SHL R0, R0, #4
    LD.F F11, [R0 + #6815754], @g
    LD.F F0, [R0 + #6815752], @g
    LD.F F12, [R0 + #6815750], @g
    LD.F F1, [R0 + #6815748], @g
    MOV.F F8, #-0.0
    LD.F F7, [R0 + #6815744], @g
    LD.F F9, [R0 + #6815746], @g
    FMA F3, F0, F8, #20
    FMA F2, F9, F8, #20
    FMA F4, F0, F8, #17
    FMA F6, F9, F8, #17
    FMA F6, F7, F6, #16
    FMA F2, F7, F2, #19
    FMA F9, F9, F8, #23
    FMA F7, F7, F9, #22
    MOV.F F10, #0.366210938
    FMA F7, F1, F7, #24
    FMA F4, F12, F4, #16
    FMA F6, F1, F6, #18
    FMA F4, F11, F4, #18
    FADD F5, F5, F7
    FRCP F7, F5
    MOV.F F9, #32767.0
    LDK F5, #28
    FMA F6, F6, F8, #26
    FMA F3, F12, F3, #19
    FMA F1, F1, F2, #21
    MOV.F F2, #8192.0
    FMA F3, F11, F3, #21
    FMA F0, F0, F8, #23
    FMAI R2, F7, F9, #29
    FMA F1, F1, F8, #26
    FMA F3, F3, F8, #30
    FMUL F6, F6, F7
    FMUL F7, F1, F7
    LDK F1, #27
    FSUB F5, F5, F7
    FADD F1, F1, F6
    FCVTI R1, F5
    FMAI R3, F4, F2, #30
    FSUB F3, F2, F3
    FCVTS F2, R2
    FCVTI R4, F3
    ST [R0 + #6881294], R2, @g
    SHL R1, R1, #16
    SHR R2, R1, #16
    ST.F [R0 + #6881286], F2, @g
    FMA F0, F12, F0, #22
    FCVTS F2, R3
    FCVTI R3, F1
    FCVTS F1, R4
    FCVTS F3, R3
    ST.F [R0 + #6881282], F3, @g
    ST.F [R0 + #6881288], F2, @g
    ADD R1, R1, R3
    FMA F0, F11, F0, #24
    FCVTS F2, R2
    ST.F [R0 + #6881284], F2, @g
    ST.F [R0 + #6881290], F1, @g
    ST [R0 + #6881280], R1, @g
    CMPF.lt R1, F10, F0
    ST [R0 + #6881292], R1, @g
    EXIT
