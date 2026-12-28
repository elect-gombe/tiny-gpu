; terrain.cpp: thread i makes the point i of the grid (row i >> 5, 32 a row) from the heights, and puts it on the screen
; C[16] z of the nearest row, C[17] x of the first column, C[18] a cell, C[19] focal length, C[20] C[21] the screen's middle and horizon, C[22] the eye's height, C[23] depth's factor, C[24] 32767
; data from 0x140000 (words): the heights, 64 a row (integers); from +2048 the water's ripple along x, from +2112 along z
    MUL R1, R29, #4
    ADD R1, R1, R31
    MOV R2, #0
    FCVTU F0, R2
    MOV R2, #1
    FCVTU F14, R2
    AND R3, R1, #31             ; column
    SHR R4, R1, #5              ; row
    SHL R5, R4, #7              ; 64 words a row, in halves
    ADD R6, R3, R3
    ADD R5, R5, R6
    ADD R5, R5, #6815744
    LD R7, [R5], @g             ; height
    LD R8, [R5 + #2], @g        ; the next along x
    LD R9, [R5 + #128], @g      ; and along z
    ADD R6, R6, #6819840        ; +2048 words
    LD R10, [R6], @g
    ADD R6, R4, R4
    ADD R6, R6, #6819968        ; +2112 words
    LD R11, [R6], @g
    CMP.lt R12, R7, #170        ; water
    FCVTS F1, R7
    FCVTS F2, R8
    FCVTS F3, R9
    ; the light of land: 13 + (h - hx) / 8 + (h - hz) / 16
    FSUB F4, F1, F2
    FSUB F5, F1, F3
    MOV R13, #8
    FCVTU F6, R13
    FRCP F6, F6
    FMUL F4, F4, F6
    FMUL F5, F5, F6
    MOV R13, #2
    FCVTU F6, R13
    FRCP F6, F6
    FMUL F5, F5, F6
    FADD F4, F4, F5
    MOV R13, #13
    FCVTU F5, R13
    FADD F4, F4, F5
    FCVTI R14, F4
    ADD R15, R10, R11
    ADD R15, R15, #13
    CMOV R14, R12, R15          ; water: 13 + the ripple
    MOV R13, #0
    MAX16 R14, R14, R13
    MOV R13, #23
    MIN16 R14, R14, R13
    AND R14, R14, #65535
    ; the kind of ground: water 0, grass 1, rock 2, snow 3
    MOV R16, #1
    MOV R13, #559
    CMP.lt R13, R13, R7
    ADD R16, R16, R13
    MOV R13, #899
    CMP.lt R13, R13, R7
    ADD R16, R16, R13
    MOV R13, #0
    CMOV R16, R12, R13
    MOV R13, #170
    CMOV R7, R12, R13           ; water lies flat
    FCVTS F1, R7
    FCVTU F7, R4
    FMA F8, F14, F0, #16
    FMA F8, F7, F8, #18         ; z
    FCVTU F7, R3
    FMA F9, F14, F0, #17
    FMA F9, F7, F9, #18         ; x
    FRCP F10, F8
    FMA F11, F9, F0, #19
    FMUL F11, F11, F10
    FMA F11, F14, F11, #20      ; x on the screen
    FMA F12, F14, F0, #22
    FSUB F12, F1, F12
    FMA F12, F12, F0, #19
    FMUL F12, F12, F10
    FMA F13, F14, F0, #21
    FSUB F12, F13, F12           ; y
    FMA F15, F10, F0, #23
    FMA F15, F14, F15, #24      ; depth - 32768
    ; how far: (z - 4096) / 128, 0 .. 62
    MOV R13, #4096
    FCVTU F16, R13
    FSUB F16, F8, F16
    MOV R13, #128
    FCVTU F17, R13
    FRCP F17, F17
    FMUL F16, F16, F17
    FCVTI R17, F16
    MOV R13, #0
    MAX16 R17, R17, R13
    MOV R13, #62
    MIN16 R17, R17, R13
    AND R17, R17, #65535
    SHL R17, R17, #8
    FCVTU F18, R17
    SHL R14, R14, #8
    FCVTU F19, R14
    FCVTI R4, F11
    FCVTI R5, F12
    FCVTI R6, F15
    FCVTS F11, R4
    FCVTS F12, R5
    FCVTS F15, R6
    AND R4, R4, #65535
    SHL R5, R5, #16
    OR R5, R5, R4
    SHL R9, R1, #4
    ADD R9, R9, #6832128        ; the points: word 0x142000
    ST [R9], R5, @g
    ST [R9 + #2], F11, @g
    ST [R9 + #4], F12, @g
    ST [R9 + #6], F15, @g
    ST [R9 + #8], F19, @g
    ST [R9 + #10], F18, @g
    ST [R9 + #12], R16, @g
    ST [R9 + #14], R6, @g
    EXIT
