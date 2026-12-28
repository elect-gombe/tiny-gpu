; toon.cpp with SHADOW=1: toon_vs.s and the model's shadow on itself, looked up in the map of depths at each vertex. A vertex of the model: turned, on the screen, its light, and its place in the outline (moved along the normal by a constant width on the screen)
; In: slot i of the shared memory (its DMA brings it): place (3 floats), normal (3 floats, 127 long), a limit (float: where the normal goes further away from the eye than this, no outline is to be seen). Out: vertex memory, a ring of 512 vertices of 4 words:
;   x | y << 16 (1/16 pixel); depth - 32768 (16 bits) | is the outline to be seen here << 16; light (float); x | y << 16 of the outline
; C[16] the map's texels a unit, C[17] cos, C[18] -sin, C[19] sin, C[20] C[21] middle and scale of x, C[22] C[23] of y, C[24] C[25] of the depth (over z),
; C[26..28] the light, C[29] the outline's width, C[30] how far off the surface the map is looked up; as an integer C[31] the place of the launch's first vertex in the ring
    MUL R1, R29, #4
    ADD R1, R1, R31
    SHL R2, R1, #5              ; the slot, from 131072 on (the bits above its place in the shared memory do not count)
    LDK R3, #31
    SHL R4, R1, #3
    ADD R3, R3, R4              ; the vertex's place in the ring (nor do those above the vertex memory's)
    MOV.F F0, #0.0
    LD F1, [R2 + #131072], @g
    LD F2, [R2 + #131074], @g
    LD F3, [R2 + #131076], @g
    LD F4, [R2 + #131078], @g
    LD F5, [R2 + #131080], @g
    LD F6, [R2 + #131082], @g
    MOV.F F19, #9.0
    FMA F7, F3, F19, #17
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
    FMA F20, F4, F1, #30        ; the vertex as the light sees it, a little off the surface
    FMA F21, F5, F2, #30
    FMA F22, F6, F3, #30
    FMA F23, F20, F0, #26
    FMA F24, F22, F0, #28
    FADD F25, F23, F24
    FMA F26, F21, F0, #27
    FADD F27, F25, F26          ; how far towards the light
    FSUB F28, F26, F25          ; (the light comes from 45 degrees above: this and the next are the map's directions, without other numbers than the light's)
    FMA F29, F20, F0, #28
    FMA F30, F22, F0, #26
    FSUB F29, F30, F29
    MOV.F F23, #32.0
    MOV.F F24, #64.0
    FMA F29, F29, F23, #16
    FMA F28, F28, F24, #16
    FCVTI R13, F29
    FCVTI R12, F28
    SHL R13, R13, #10
    ADD R12, R12, R13
    AND R13, R12, #-2
    LD R13, [R13 + #7274496], @g    ; the map (toon.cpp: FAR(MAP)), two texels
    SHL R12, R12, #4
    SHR R13, R13, R12           ; (the lower 5 bits count)
    FCVTS F29, R13
    FADD F29, F29, F27          ; below 0: something is nearer to the light
    AND R13, F29, #-2147483648
    OR R12, F12, R13
    ST [R3 + #4], R12, @g       ; light: below 0 in the shadow too
    FMA F13, F6, F0, #17
    FMA F13, F4, F13, #18       ; the normal's z (away from the eye)
    FMA F15, F6, F0, #19
    FMA F15, F4, F15, #17       ; the normal's x
    FMUL F17, F15, F17
    FMUL F18, F5, F18
    FADD F13, F13, F17
    FADD F13, F13, F18          ; along the line from the eye
    LD F14, [R2 + #131084], @g
    CMPF.lt R8, F13, F14        ; so near to the edge of what is seen that a triangle seen from the front may meet here
    SHL R8, R8, #16
    OR R7, R7, R8
    ST [R3 + #2], R7, @g
    FMA F15, F15, F8, #29
    FMA F16, F5, F0, #29
    FSUB F16, F10, F16
    FCVTI R9, F15
    FCVTI R10, F16
    SHL R10, R10, #16
    OR R9, R9, R10
    ST [R3 + #6], R9, @g
    MOV R11, #131072
    ST [R2 + #131096], R11, @g
    EXIT
