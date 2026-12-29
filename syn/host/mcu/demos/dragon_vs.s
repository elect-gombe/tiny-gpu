; shaders/demos/model.cpp: dragon_vs
; python3 tools/shc/shc.py shaders/demos/model.cpp -f dragon_vs -o syn/host/mcu/demos/dragon_vs.s
    SHL R0, R29, #2
    MOV.F F6, #32767.0
    LDK R1, #31
    ADD R0, R0, R31
    ADD R0, R0, R1
    SHL R1, R0, #3
    LD.F F4, [R1 + #5505026], @g
    LD.F F2, [R1 + #5505024], @g
    MOV.F F7, #-0.0
    FMA F1, F4, F7, #17
    LD.F F0, [R1 + #5505028], @g
    FMA F3, F2, F1, #16
    LD R1, [R1 + #5505030], @g
    FMA F5, F4, F7, #20
    LDK F1, #28
    FMA F4, F4, F7, #23
    FMA F3, F0, F3, #18
    FMA F4, F2, F4, #22
    FMA F2, F2, F5, #19
    SHR R3, R1, #16
    FMA F3, F3, F7, #26
    FMA F4, F0, F4, #24
    FMA F2, F0, F2, #21
    LDK F0, #25
    FADD F4, F0, F4
    LDK F0, #27
    FRCP F5, F4
    AND R2, R1, #255
    FMUL F3, F3, F5
    FMA F2, F2, F7, #26
    FADD F0, F0, F3
    ADD R2, R2, #-128
    SHR R1, R1, #8
    AND R1, R1, #255
    FMUL F2, F2, F5
    FSUB F1, F1, F2
    AND R4, R3, #255
    ADD R3, R1, #-128
    FCVTI R1, F1
    FCVTS F4, R2
    FCVTI R2, F0
    SHL R1, R1, #16
    ADD R4, R4, #-128
    FCVTS F0, R2
    ADD R2, R1, R2
    SHL R0, R0, #4
    FCVTS F2, R4
    FCVTS F1, R3
    FMA F3, F1, F7, #17
    FMA F3, F4, F3, #16
    FMAI R3, F5, F6, #29
    SHR R1, R1, #16
    FMA F3, F2, F3, #18
    FMA F5, F1, F7, #20
    MOV.F F1, #0.0
    FMA F5, F4, F5, #19
    FCVTS F4, R1
    FMA F3, F3, F7, #30
    ST [R0 + #5898254], R3, @g
    FMA F2, F2, F5, #21
    FMA F2, F2, F7, #30
    ST.F [R0 + #5898244], F4, @g
    FCVTI R1, F3
    FSUB F1, F1, F2
    FCVTS F2, R3
    ST.F [R0 + #5898246], F2, @g
    FCVTI R3, F1
    FCVTS F1, R3
    ST.F [R0 + #5898242], F0, @g
    ST [R0 + #5898240], R2, @g
    FCVTS F0, R1
    ST.F [R0 + #5898250], F1, @g
    ST.F [R0 + #5898248], F0, @g
    EXIT
