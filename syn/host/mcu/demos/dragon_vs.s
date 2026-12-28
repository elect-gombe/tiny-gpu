; model.cpp with DRAGON: thread i turns vertex C[31] + i of the model and puts it on the screen
; C[16..24] the turn (rows x, y, z), C[25] the eye's distance, C[26] focal length (1/16 pixel), C[27] C[28] the screen's middle, C[29] the depth's factor,
; C[30] texels of the ball a unit of a normal's byte; as an integer C[31] this launch's first vertex. A vertex: place (3 floats), the normal (a byte each, 128 is 0)
    MUL R1, R29, #4
    ADD R1, R1, R31
    LDK R2, #31
    ADD R1, R1, R2              ; the vertex
    MOV R2, #0
    FCVTU F0, R2
    MOV R2, #1
    FCVTU F14, R2
    SHL R3, R1, #3              ; 4 words a vertex, in 16-bit halves
    ADD R3, R3, #5505024        ; the mesh: word 0x0A0000
    LD F1, [R3], @g
    LD F2, [R3 + #2], @g
    LD F3, [R3 + #4], @g
    LD R10, [R3 + #6], @g
    FMA F7, F1, F0, #16
    FMA F7, F2, F7, #17
    FMA F7, F3, F7, #18
    FMA F8, F1, F0, #19
    FMA F8, F2, F8, #20
    FMA F8, F3, F8, #21
    FMA F9, F1, F0, #22
    FMA F9, F2, F9, #23
    FMA F9, F3, F9, #24
    FMA F9, F14, F9, #25        ; z from the eye
    FRCP F15, F9
    FMA F16, F7, F0, #26
    FMUL F16, F16, F15
    FMA F16, F14, F16, #27      ; x on the screen
    FMA F17, F8, F0, #26
    FMUL F17, F17, F15
    FMA F18, F14, F0, #28
    FSUB F17, F18, F17          ; y
    FMA F19, F15, F0, #29
    MOV R2, #32767
    FCVTU F21, R2
    FADD F19, F19, F21          ; depth - 32768
    AND R11, R10, #255          ; the normal, a byte each
    SUB R11, R11, #128
    FCVTS F1, R11
    SHR R11, R10, #8
    AND R11, R11, #255
    SUB R11, R11, #128
    FCVTS F2, R11
    SHR R11, R10, #16
    AND R11, R11, #255
    SUB R11, R11, #128
    FCVTS F3, R11
    FMA F20, F1, F0, #16        ; turned
    FMA F20, F2, F20, #17
    FMA F20, F3, F20, #18
    FMA F23, F1, F0, #19
    FMA F23, F2, F23, #20
    FMA F23, F3, F23, #21
    FMA F20, F20, F0, #30       ; u - 128 texels: the ball's picture, by the direction
    FMA F23, F23, F0, #30
    FSUB F23, F0, F23
    FCVTI R7, F20
    FCVTI R8, F23
    FCVTS F20, R7
    FCVTS F23, R8
    FCVTI R4, F16
    FCVTI R5, F17
    FCVTI R6, F19
    FCVTS F16, R4
    FCVTS F17, R5
    FCVTS F19, R6
    AND R4, R4, #65535
    SHL R5, R5, #16
    OR R5, R5, R4
    SHL R9, R1, #4
    ADD R9, R9, #5898240        ; the turned vertices: word 0x0D0000
    ST [R9], R5, @g
    ST [R9 + #2], F16, @g
    ST [R9 + #4], F17, @g
    ST [R9 + #6], F19, @g
    ST [R9 + #8], F20, @g
    ST [R9 + #10], F23, @g
    ST [R9 + #14], R6, @g
    EXIT
