; model.cpp: thread q makes the record of the quad C[19] + q of the model: as knot_setup.s, but the four corners are in a list, and a triangle seen from behind is left out
; (as integers: C[19] this launch's first quad; C[20] as a float: +1 or -1, which way round a front face goes). A quad in the list: i0 | i1 << 16, i2 | i3 << 16;
; bit 15 of i0: seen from both sides
    MUL R1, R29, #4
    ADD R1, R1, R31
    LDK R2, #19
    ADD R1, R1, R2              ; q
    MOV R2, #0
    FCVTU F0, R2
    SHL R3, R1, #2              ; 2 words a quad
    ADD R3, R3, #5767168        ; the list: word 0x0C0000
    LD R14, [R3], @g
    LD R15, [R3 + #2], @g
    SHR R18, R14, #15
    AND R18, R18, #1            ; both sides
    AND R10, R14, #32767
    SHR R11, R14, #16
    AND R12, R15, #65535
    SHR R13, R15, #16
    MOV R19, #32767             ; the nearest depth
    SHL R10, R10, #4
    ADD R10, R10, #5898240
    LD R14, [R10], @g
    LD F1, [R10 + #2], @g
    LD F5, [R10 + #4], @g
    LD F9, [R10 + #6], @g
    LD F13, [R10 + #8], @g
    LD F17, [R10 + #10], @g
    LD R20, [R10 + #14], @g
    MIN16 R19, R19, R20
    SHL R11, R11, #4
    ADD R11, R11, #5898240
    LD R15, [R11], @g
    LD F2, [R11 + #2], @g
    LD F6, [R11 + #4], @g
    LD F10, [R11 + #6], @g
    LD F14, [R11 + #8], @g
    LD F18, [R11 + #10], @g
    LD R20, [R11 + #14], @g
    MIN16 R19, R19, R20
    SHL R12, R12, #4
    ADD R12, R12, #5898240
    LD R16, [R12], @g
    LD F3, [R12 + #2], @g
    LD F7, [R12 + #4], @g
    LD F11, [R12 + #6], @g
    LD F15, [R12 + #8], @g
    LD F19, [R12 + #10], @g
    LD R20, [R12 + #14], @g
    MIN16 R19, R19, R20
    SHL R13, R13, #4
    ADD R13, R13, #5898240
    LD R17, [R13], @g
    LD F4, [R13 + #2], @g
    LD F8, [R13 + #4], @g
    LD F12, [R13 + #6], @g
    LD F16, [R13 + #8], @g
    LD F20, [R13 + #10], @g
    LD R20, [R13 + #14], @g
    MIN16 R19, R19, R20
    FSUB F2, F2, F1
    FSUB F3, F3, F1
    FSUB F4, F4, F1
    FSUB F6, F6, F5
    FSUB F7, F7, F5
    FSUB F8, F8, F5
    FSUB F10, F10, F9
    FSUB F11, F11, F9
    FSUB F12, F12, F9
    FSUB F14, F14, F13
    FSUB F15, F15, F13
    FSUB F16, F16, F13
    FSUB F18, F18, F17
    FSUB F19, F19, F17
    FSUB F20, F20, F17
    FMUL F21, F2, F7
    FMUL F31, F6, F3
    FSUB F21, F21, F31
    FMUL F22, F3, F8
    FMUL F31, F7, F4
    FSUB F22, F22, F31
    MOV R2, #255                ; |area| < 16 (of 1/256 pixel^2): nothing to draw
    FCVTU F30, R2
    FMUL F23, F21, F21
    CMPF.lt R21, F23, F30       ; the first has no area
    FMUL F23, F22, F22
    CMPF.lt R22, F23, F30       ; the second has none
    CMPF.lt R23, F21, F0
    CMPF.lt R24, F22, F0        ; their signs
    FMA F25, F21, F0, #20
    CMPF.lt R25, F25, F0        ; seen from behind
    FMA F25, F22, F0, #20
    CMPF.lt R26, F25, F0
    XOR R2, R18, #1
    AND R25, R25, R2
    AND R26, R26, R2
    OR R21, R21, R25
    OR R22, R22, R26
    FRCP F23, F21
    FRCP F24, F22
    ADD R7, R1, R1
    ADD R8, R7, #6324224
    ADD R8, R8, #0               ; the y table: word 0x104000 + q
    SHL R7, R1, #6              ; 32 words a record
    ADD R7, R7, #6422528
    ADD R7, R7, #0               ; the record: word 0x110000 + 32 q
    ADD R25, R7, #34            ; the second triangle's numbers: words 17 ..
    MOV R26, R7
    CMOV R26, R21, R25          ; where the first's go (to the second's place if it has no area)
    MOV R27, R25
    CMOV R27, R21, R7           ; and the second's
    ST [R26 + #0], F9, @g
    FMUL F25, F10, F7
    FMUL F26, F11, F6
    FSUB F25, F25, F26
    FMUL F25, F25, F23
    ST [R26 + #2], F25, @g
    FMUL F25, F11, F2
    FMUL F26, F10, F3
    FSUB F25, F25, F26
    FMUL F25, F25, F23
    ST [R26 + #4], F25, @g
    ST [R26 + #6], F13, @g
    FMUL F25, F14, F7
    FMUL F26, F15, F6
    FSUB F25, F25, F26
    FMUL F25, F25, F23
    ST [R26 + #8], F25, @g
    FMUL F25, F15, F2
    FMUL F26, F14, F3
    FSUB F25, F25, F26
    FMUL F25, F25, F23
    ST [R26 + #10], F25, @g
    ST [R26 + #12], F17, @g
    FMUL F25, F18, F7
    FMUL F26, F19, F6
    FSUB F25, F25, F26
    FMUL F25, F25, F23
    ST [R26 + #14], F25, @g
    FMUL F25, F19, F2
    FMUL F26, F18, F3
    FSUB F25, F25, F26
    FMUL F25, F25, F23
    ST [R26 + #16], F25, @g
    ST [R27 + #0], F9, @g
    FMUL F25, F11, F8
    FMUL F26, F12, F7
    FSUB F25, F25, F26
    FMUL F25, F25, F24
    ST [R27 + #2], F25, @g
    FMUL F25, F12, F3
    FMUL F26, F11, F4
    FSUB F25, F25, F26
    FMUL F25, F25, F24
    ST [R27 + #4], F25, @g
    ST [R27 + #6], F13, @g
    FMUL F25, F15, F8
    FMUL F26, F16, F7
    FSUB F25, F25, F26
    FMUL F25, F25, F24
    ST [R27 + #8], F25, @g
    FMUL F25, F16, F3
    FMUL F26, F15, F4
    FSUB F25, F25, F26
    FMUL F25, F25, F24
    ST [R27 + #10], F25, @g
    ST [R27 + #12], F17, @g
    FMUL F25, F19, F8
    FMUL F26, F20, F7
    FSUB F25, F25, F26
    FMUL F25, F25, F24
    ST [R27 + #14], F25, @g
    FMUL F25, F20, F3
    FMUL F26, F19, F4
    FSUB F25, F25, F26
    FMUL F25, F25, F24
    ST [R27 + #16], F25, @g
    ; the corners: the first triangle's three, then the fourth (the first again: no second one)
    OR R28, R21, R22             ; one has no area
    MOV R2, R15
    CMOV R2, R21, R16
    MOV R9, R16
    CMOV R9, R21, R17
    MOV R20, R17
    CMOV R20, R28, R14
    ST [R7 + #26], R14, @g
    ST [R7 + #28], R2, @g
    ST [R7 + #30], R9, @g
    ST [R7 + #32], R20, @g
    ; word 12: the nearest depth, the signs
    SUB R19, R19, #2
    AND R19, R19, #65535
    CMOV R23, R21, R24
    SHL R23, R23, #31
    OR R19, R19, R23
    XOR R2, R28, #1
    AND R24, R24, R2
    SHL R24, R24, #30
    OR R19, R19, R24
    ST [R7 + #24], R19, @g
    ; the box around the corners, and whether it is on the screen
    MIN16 R2, R14, R15
    MIN16 R2, R2, R16
    MIN16 R2, R2, R17    ; least x
    MAX16 R9, R14, R15
    MAX16 R9, R9, R16
    MAX16 R9, R9, R17    ; most x
    SHR R14, R14, #16
    SHR R15, R15, #16
    SHR R16, R16, #16
    SHR R17, R17, #16
    MIN16 R10, R14, R15
    MIN16 R10, R10, R16
    MIN16 R10, R10, R17
    MAX16 R11, R14, R15
    MAX16 R11, R11, R16
    MAX16 R11, R11, R17
    MOV R3, #0
    MAX16 R2, R2, R3
    MAX16 R10, R10, R3
    MOV R3, #16368
    MIN16 R9, R9, R3
    MIN16 R11, R11, R3
    ; (signed 16 bits -> 32)
    AND R2, R2, #65535
    XOR R2, R2, #32768
    SUB R2, R2, #32768
    AND R9, R9, #65535
    XOR R9, R9, #32768
    SUB R9, R9, #32768
    AND R10, R10, #65535
    XOR R10, R10, #32768
    SUB R10, R10, #32768
    AND R11, R11, #65535
    XOR R11, R11, #32768
    SUB R11, R11, #32768
    MOV R3, #8
    CMP.lt R12, R3, R9
    CMP.lt R13, R3, R11
    AND R12, R12, R13
    MOV R3, #10240
    CMP.lt R13, R2, R3
    AND R12, R12, R13
    MOV R3, #7680
    CMP.lt R13, R10, R3
    AND R12, R12, R13
    AND R13, R21, R22
    XOR R13, R13, #1
    AND R12, R12, R13          ; one has an area
    SUB R9, R9, #8
    AND R9, R9, #64512
    SHL R9, R9, #10
    SUB R11, R11, #8
    AND R11, R11, #64512
    SHL R11, R11, #16
    OR R9, R9, R11
    AND R10, R10, #64512
    OR R9, R9, R10
    AND R2, R2, #64512
    SHR R2, R2, #6
    OR R9, R9, R2
    MOV R3, #2147516415        ; no lines (0x80007FFF)
    CMOV R3, R12, R9
    ST [R8], R3, @g
    EXIT
