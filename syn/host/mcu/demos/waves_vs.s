; waves.cpp: thread q makes the record of a half of the ball q (row q >> 5, 32 a row, the first 28 of them): a ball is a hexagon, two pairs of triangles
; C[16] the half (+1: upper, -1: lower), C[17] C[18] cos sin of the turn, C[19] the eye's distance, C[20] its height (negative), C[21] C[22] cos sin of its look,
; C[23] focal length, C[24] C[25] the screen's middle, C[26] the depth's factor, C[27] 32767, C[28] as an integer: the half's first pair
; data from 0x140000 (words): the wave along x (32), along z (+32)
    MUL R1, R29, #4
    ADD R1, R1, R31             ; q
    MOV R2, #0
    FCVTU F0, R2
    MOV R2, #1
    FCVTU F14, R2
    AND R3, R1, #31             ; column
    SHR R4, R1, #5              ; row
    ADD R5, R3, R3
    ADD R5, R5, #6815744
    LD R6, [R5], @g
    ADD R5, R4, R4
    ADD R5, R5, #6815808
    LD R7, [R5], @g
    ADD R6, R6, R7              ; the wave here
    FCVTS F1, R3
    FCVTS F2, R4
    FADD F1, F1, F1             ; gx = (2 i - 27) * 150
    MOV R8, #27
    FCVTU F3, R8
    FSUB F1, F1, F3
    MOV R8, #150
    FCVTU F3, R8
    FMUL F1, F1, F3
    FADD F2, F2, F2             ; gz = (2 j - 25) * 150
    MOV R8, #25
    FCVTU F4, R8
    FSUB F2, F2, F4
    FMUL F2, F2, F3
    FCVTS F5, R6                ; y = wave / 128
    MOV R8, #128
    FCVTU F6, R8
    FRCP F6, F6
    FMUL F5, F5, F6
    FMA F7, F1, F0, #17
    FMA F7, F2, F7, #18         ; x = gx cos + gz sin
    FMA F8, F2, F0, #17
    FMA F9, F1, F0, #18
    FSUB F8, F8, F9             ; z = gz cos - gx sin
    FMA F5, F14, F5, #20        ; y from the eye
    FMA F8, F14, F8, #19        ; z from the eye
    FMA F10, F5, F0, #21
    FMA F10, F8, F10, #22       ; up, as the eye sees it
    FMA F11, F8, F0, #21
    FMA F12, F5, F0, #22
    FSUB F11, F11, F12          ; and away
    FRCP F13, F11
    FMA F15, F7, F0, #23
    FMUL F15, F15, F13
    FMA F15, F14, F15, #24      ; the middle's x
    FMA F16, F10, F0, #23
    FMUL F16, F16, F13
    FMA F17, F14, F0, #25
    FSUB F16, F17, F16          ; and y
    FMA F18, F13, F0, #26
    FMA F18, F14, F18, #27      ; depth - 32768
    FCVTS F19, R6               ; the ball's size: (90 + wave / 512) * focal / away
    MOV R8, #512
    FCVTU F20, R8
    FRCP F20, F20
    FMUL F19, F19, F20
    MOV R8, #90
    FCVTU F20, R8
    FADD F19, F19, F20
    FMA F19, F19, F0, #23
    FMUL F19, F19, F13          ; r
    FMA F21, F19, F0, #16       ; r, or -r for the lower half
    MOV R9, #12000              ; the crests take the other picture (u 96 instead of 32)
    CMP.lt R9, R9, R6
    SHL R9, R9, #14
    ADD R9, R9, #8192
    FCVTU F22, R9
    MOV R8, #2                  ; the corners: (1, 0), (1/2, -0.866), (-1/2, -0.866), (-1, 0)
    FCVTU F23, R8
    FRCP F23, F23
    FMUL F24, F21, F23          ; r / 2
    MOV R8, #222
    FCVTU F25, R8
    MOV R8, #256
    FCVTU F26, R8
    FRCP F26, F26
    FMUL F25, F25, F26
    FMUL F25, F21, F25          ; 0.866 r
    FADD F1, F15, F21
    FADD F2, F15, F24
    FSUB F3, F15, F24
    FSUB F4, F15, F21
    FSUB F5, F16, F25
    FCVTI R10, F1
    FCVTI R11, F2
    FCVTI R12, F3
    FCVTI R13, F4
    FCVTI R14, F16
    FCVTI R15, F5
    SHL R14, R14, #16
    SHL R15, R15, #16
    AND R10, R10, #65535
    OR R10, R10, R14
    AND R11, R11, #65535
    OR R11, R11, R15
    AND R12, R12, #65535
    OR R12, R12, R15
    AND R13, R13, #65535
    OR R13, R13, R14
    MOV R8, #7680               ; the planes: depth flat; u, v at the first corner and 30 texels over r
    FCVTU F27, R8
    FRCP F28, F19
    FMUL F28, F27, F28
    FMA F29, F14, F0, #16
    FMUL F29, F29, F27
    FADD F29, F22, F29          ; u at the first corner: the middle, +- 30 texels
    MOV R8, #8192
    FCVTU F30, R8
    LDK R16, #28
    ADD R16, R16, R1            ; the pair
    SHL R7, R16, #6
    ADD R7, R7, #6946816
    ADD R17, R16, R16
    ADD R17, R17, #7225344
    ST [R7], F18, @g
    ST [R7 + #2], F0, @g
    ST [R7 + #4], F0, @g
    ST [R7 + #6], F29, @g
    ST [R7 + #8], F28, @g
    ST [R7 + #10], F0, @g
    ST [R7 + #12], F30, @g
    ST [R7 + #14], F0, @g
    ST [R7 + #16], F28, @g
    ST [R7 + #34], F18, @g
    ST [R7 + #36], F0, @g
    ST [R7 + #38], F0, @g
    ST [R7 + #40], F29, @g
    ST [R7 + #42], F28, @g
    ST [R7 + #44], F0, @g
    ST [R7 + #46], F30, @g
    ST [R7 + #48], F0, @g
    ST [R7 + #50], F28, @g
    ST [R7 + #26], R10, @g
    ST [R7 + #28], R11, @g
    ST [R7 + #30], R12, @g
    ST [R7 + #32], R13, @g
    FCVTI R19, F18
    SUB R19, R19, #2
    AND R19, R19, #65535
    OR R19, R19, #3221225472    ; both triangles turn the same way
    ST [R7 + #24], R19, @g
    ; whether there is something to draw, and its box
    FADD F1, F15, F19           ; most x
    FSUB F2, F15, F19           ; least x
    FADD F3, F16, F19           ; most y
    FSUB F4, F16, F19           ; least y
    MOV R8, #8
    FCVTU F6, R8
    CMPF.lt R2, F6, F1
    CMPF.lt R9, F6, F3
    AND R2, R2, R9
    MOV R8, #10240
    FCVTU F6, R8
    CMPF.lt R9, F2, F6
    AND R2, R2, R9
    MOV R8, #7680
    FCVTU F6, R8
    CMPF.lt R9, F4, F6
    AND R2, R2, R9
    MOV R8, #20
    FCVTU F6, R8
    CMPF.lt R9, F6, F19         ; r > 20
    AND R2, R2, R9
    MOV R8, #1024
    FCVTU F6, R8
    CMPF.lt R9, F6, F11         ; not at the eye
    AND R2, R2, R9
    CMP.lt R9, R3, #28
    AND R2, R2, R9
    FCVTI R10, F1
    FCVTI R11, F2
    FCVTI R12, F3
    FCVTI R13, F4
    MOV R8, #0
    MAX16 R11, R11, R8
    MAX16 R13, R13, R8
    MOV R8, #16368
    MIN16 R10, R10, R8
    MIN16 R12, R12, R8
    AND R10, R10, #65535
    AND R11, R11, #65535
    AND R12, R12, #65535
    AND R13, R13, #65535
    SUB R10, R10, #8
    AND R10, R10, #64512
    SHL R10, R10, #10
    SUB R12, R12, #8
    AND R12, R12, #64512
    SHL R12, R12, #16
    OR R10, R10, R12
    AND R13, R13, #64512
    OR R10, R10, R13
    AND R11, R11, #64512
    SHR R11, R11, #6
    OR R10, R10, R11
    MOV R8, #2147516415         ; no lines
    CMOV R8, R2, R10
    ST [R17], R8, @g
    EXIT
