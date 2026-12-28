; order STEP=3 LFP=9 LINT=6 LMEM=44 0=-3 1=15 2=10 3=-3 4=-13 5=-122 6=6 7=-9 8=-19 9=5 10=-50 11=6 12=-16 13=140 14=64 15=-30 16=-8 17=6 19=13 20=-8 21=-17 22=-2 23=-21 24=-10 25=-53 26=-12 27=16 29=4 30=-6 31=29 32=1 33=-9 35=23 36=-4 37=34 38=-11 40=68 41=2 43=-118 44=-41 45=51 48=-49 49=-29 50=-119 53=37 54=-21 55=-23
; toon.cpp: a vertex of the model: turned, on the screen, its light, and its place in the outline (moved along the normal by a constant width on the screen)
; In: slot i of the shared memory (its DMA brings it): place (3 floats), normal (3 floats, 127 long), a limit (float: where the normal goes further away from the eye than this, no outline is to be seen). Out: vertex memory, a ring of 512 vertices of 4 words:
;   x | y << 16 (1/16 pixel); depth - 32768 (16 bits) | is the outline to be seen here << 16; light (float); x | y << 16 of the outline
; C[16] the eye's distance, C[17] cos, C[18] -sin, C[19] sin, C[20] C[21] middle and scale of x, C[22] C[23] of y, C[24] C[25] of the depth (over z),
; C[26..28] the light, C[29] C[30] the outline's width (x, y); as an integer C[31] the place of the launch's first vertex in the ring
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
    LD F14, [R2 + #131084], @g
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
    ST [R2 + #131096], R11, @g  ; last
    EXIT
