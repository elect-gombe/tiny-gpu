; julia.cpp, mandel.cpp: 640 x 480. A launch does 320 pixels, every second one of a row: first the even pixels of the even rows, each written to its 2 x 2 block; then, in three launches a
; pair of rows, the ones between: a pixel whose neighbours among the first have all one colour has it already, the others are computed. (demo.py puts in what stands behind @: fractal())
; C[16] x of the first pixel, C[17] from pixel to pixel; C[18] the set's c, y; C[19] 2.0; C[20] 4.0; C[21] C[22] the set's c, x: C[21] + C[22] * the pixel's; C[23] the row's y
; as integers: C[24] the row that is written (its address in 16-bit halves); C[25] the row of the first pixels, 0: they are done now; C[26] C[27] from there to the neighbours right and
; below, 0: none; C[28] the half of the word that stays (a mask); C[29] the colours; C[30] from the word to the other one that is written
    MUL R1, R29, #4
    ADD R1, R1, R31             ; i
    LDK R2, #24
    ADD R2, R2, R1
    ADD R2, R2, R1              ; the word that is written
    MOV R3, #0                  ; what is there
    MOV R4, #0                  ; 1: the thread has its colour already
    LDK R6, #25
    CMP.eq R9, R6, #0
    MUL R9, R9, #-1
    VOTE R9
    BRALL START
    ADD R7, R1, #1
    MOV R8, #319
    MIN16 R7, R7, R8            ; (the last column's neighbour: itself)
    SUB R7, R7, R1
    LDK R8, #26
    MUL R7, R7, R8
    ADD R6, R6, R1
    ADD R6, R6, R1
    ADD R7, R6, R7
    LDK R8, #27
    ADD R9, R6, R8
    ADD R10, R7, R8
    LD R3, [R2], @g
    LD R5, [R6], @g
    LD R7, [R7], @g
    LD R9, [R9], @g
    LD R10, [R10], @g
    XOR R7, R7, R5
    XOR R9, R9, R5
    XOR R10, R10, R5
    OR R7, R7, R9
    OR R7, R7, R10
    AND R7, R7, #65535
    CMP.eq R4, R7, #0           ; all the same
    MUL R9, R4, #-1
    VOTE R9
    BRALL OUT
START:
    MOV R8, #0
    FCVTU F0, R8
    LDK F7, #20
    FCVTU F2, R1
    FMAC F3, F2, #17            ; zx: the pixel
    LDK F4, #23                 ; zy
    FMAC F5, F3, #22            ; cx (cy: C[18])
    MOV R12, R4                 ; 1: done
    MOV R13, #0                 ; its turns
    MOV R11, #-@TURNS           ; the turns the others have done, less TURNS
@INSIDE
EXACT:                          ; four turns, each looked at
    XOR R14, R12, #1
    ADD R8, R11, #@TURNS
    CMOV R13, R14, R8
@EXACT
    XOR R12, R14, #1
    ADD R11, R11, #4
    MUL R9, R11, R14            ; less than 0: goes on
    CMP.eq R9, R9, #0
    MUL R9, R9, #-1
    VOTE R9
    BRALL DONE
FAST:                           ; four turns, looked at once (who is out of the circle does not come back), from F3 F4 R11 to F13 F14 R15
@FAST F3 F4 R11 F13 F14 R15
    BRALL FAST2
    BR EXACT                    ; one is out: the four again
FAST2:                          ; and back
@FAST F13 F14 R15 F3 F4 R11
    BRALL FAST
    MOV R11, R15
    FADD F3, F13, F0
    FADD F4, F14, F0
    BR EXACT
DONE:
    LDK R6, #29
    ADD R6, R6, R13
    ADD R6, R6, R13
    LD R8, [R6], @g             ; the colour of so many turns, twice
    LDK R9, #28
    AND R10, R3, R9
    XOR R9, R9, #-1
    AND R8, R8, R9
    OR R8, R8, R10
    CMOV R8, R4, R3
    ST [R2], R8, @g
    LDK R9, #30
    ADD R9, R9, R2
    ST [R9], R8, @g
OUT:
    EXIT
