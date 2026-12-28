; toon.cpp: a vertex of the model: turned, on the screen, its light, and its place in the outline (moved along the normal by a constant width on the screen)
; In: slot i of the shared memory (its DMA brings it): place (3 floats), normal (3 floats, 127 long), a limit (float: where the normal goes further away from the eye than this, no outline is to be seen). Out: vertex memory, a ring of 512 vertices of 4 words:
;   x | y << 16 (1/16 pixel); depth - 32768 (16 bits) | is the outline to be seen here << 16; light (float); x | y << 16 of the outline
; C[16] the eye's distance, C[17] cos, C[18] -sin, C[19] sin, C[20] C[21] middle and scale of x, C[22] C[23] of y, C[24] C[25] of the depth (over z),
; C[26..28] the light, C[29] C[30] the outline's width (x, y); as an integer C[31] the launch's first vertex
    MUL R1, R29, #4
    ADD R1, R1, R31
    AND R2, R1, #255
    SHL R2, R2, #5
    ADD R2, R2, #131072         ; the slot
    LDK R3, #31
    ADD R3, R3, R1
    SHL R3, R3, #3
    AND R3, R3, #4095
    ADD R3, R3, #49152          ; the vertex's place in the ring
    MOV R4, #0                  ; zero
    FCVTU F0, R4
    LD F1, [R2], @g
    LD F2, [R2 + #2], @g
    LD F3, [R2 + #4], @g
    LD F4, [R2 + #6], @g
    LD F5, [R2 + #8], @g
    LD F6, [R2 + #10], @g
    FMAC F7, F3, #17
    FMA F7, F1, F7, #18         ; z from the eye
    FMA F8, F3, F0, #19
    FMA F8, F1, F8, #17         ; x
    FRCP F9, F7
    FMUL F17, F8, F9
    FMUL F18, F2, F9
    FMAC F8, F17, #21           ; x on the screen
    FMAC F10, F18, #23          ; y
    FMAC F11, F9, #25           ; depth - 32768
    FCVTI R5, F8
    FCVTI R6, F10
    FCVTI R7, F11
    SHL R6, R6, #16
    OR R5, R5, R6
    ST [R3], R5, @g
    FMA F12, F4, F0, #26
    FMA F12, F5, F12, #27
    FMA F12, F6, F12, #28
    ST [R3 + #4], F12, @g       ; light
    FMA F13, F6, F0, #17
    FMA F13, F4, F13, #18       ; the normal's z (away from the eye)
    FMA F15, F6, F0, #19
    FMA F15, F4, F15, #17       ; the normal's x
    FMUL F17, F15, F17
    FMUL F18, F5, F18
    FADD F13, F13, F17
    FADD F13, F13, F18          ; along the line from the eye
    LD F14, [R2 + #12], @g
    CMPF.lt R8, F13, F14        ; so near to the edge of what is seen that a triangle seen from the front may meet here
    SHL R8, R8, #16
    OR R7, R7, R8
    ST [R3 + #2], R7, @g
    FMA F15, F15, F8, #29
    FMA F16, F5, F10, #30
    FCVTI R9, F15
    FCVTI R10, F16
    SHL R10, R10, #16
    OR R9, R9, R10
    ST [R3 + #6], R9, @g
    MOV R11, #131072
    MOV R12, R2                 ; (a register of its own: sched32.py keeps the store behind the loads)
    ST [R12 + #24], R11, @g     ; the slot is free
    EXIT
