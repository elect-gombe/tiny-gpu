; shaders/demos/model.cpp: model_vs
; python3 tools/shc/shc.py shaders/demos/model.cpp -f model_vs -o syn/host/mcu/demos/model_vs.s
    LDK R1, #31
    SHL R0, R29, #2
    MOV.F F3, #-0.0
    ADD R0, R0, R31
    ADD R0, R0, R1
    SHL R2, R0, #3
    LD R1, [R2 + #5505030], @g
    LDK F0, #25
    LD.F F5, [R2 + #5505024], @g
    LD.F F2, [R2 + #5505028], @g
    LD.F F4, [R2 + #5505026], @g
    SHR R2, R1, #16
    FMA F1, F4, F3, #23
    ADD R2, R2, #-32768
    FMA F7, F5, F1, #22
    FMA F6, F4, F3, #17
    LDK F1, #28
    FMA F7, F2, F7, #24
    FMA F4, F4, F3, #20
    FADD F0, F0, F7
    FRCP F0, F0
    FMA F4, F5, F4, #19
    FMA F4, F2, F4, #21
    FMA F5, F5, F6, #16
    ADD R1, R1, #-32768
    FMA F2, F2, F5, #18
    FMA F4, F4, F3, #26
    FMUL F5, F4, F0
    FMA F2, F2, F3, #26
    MOV.F F3, #32767.0
    FCVTS F4, R1
    FSUB F1, F1, F5
    SHL R0, R0, #4
    FCVTI R1, F1
    SHL R1, R1, #16
    LDK F1, #27
    ST.F [R0 + #5898248], F4, @g
    FMUL F2, F2, F0
    FMAI R3, F0, F3, #29
    FCVTS F0, R2
    SHR R2, R1, #16
    ST.F [R0 + #5898250], F0, @g
    ST [R0 + #5898254], R3, @g
    FCVTS F0, R2
    FADD F1, F1, F2
    FCVTI R2, F1
    FCVTS F1, R3
    ST.F [R0 + #5898246], F1, @g
    FCVTS F1, R2
    ST.F [R0 + #5898242], F1, @g
    ADD R1, R1, R2
    ST.F [R0 + #5898244], F0, @g
    ST [R0 + #5898240], R1, @g
    EXIT
