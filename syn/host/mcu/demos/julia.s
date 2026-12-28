; julia.cpp: thread i draws pixel i of one row of the Julia set (320 x 240, shown doubled: a word holds two pixels, two rows are written)
; C[16] x of the first pixel, C[17] step in x, C[18] the row's y, C[19] C[20] the set's c, C[22] 4.0; as integers: C[21] the row's address in the frame, C[23] the colours (16-bit halves)
    MUL R1, R29, #4
    ADD R1, R1, R31             ; i
    MOV R2, #0
    FCVTU F0, R2
    MOV R2, #1
    FCVTU F1, R2
    FCVTU F2, R1
    FMA F3, F1, F0, #16
    FMA F3, F2, F3, #17         ; zx = i * step + first
    FMA F4, F1, F0, #18         ; zy
    FMA F5, F1, F0, #19
    FMA F6, F1, F0, #20
    FMA F7, F1, F0, #22
    MOV R4, #0                  ; n
L:
    FMUL F8, F3, F3
    FMUL F9, F4, F4
    FADD F10, F8, F9
    CMPF.le R6, F10, F7
    CMP.lt R7, R4, #64
    AND R6, R6, R7
    BZ R6, E, E                 ; a thread that is done waits at E
    FMUL F4, F3, F4
    FADD F4, F4, F4
    FADD F4, F4, F6             ; zy = 2 zx zy + cy
    FSUB F3, F8, F9
    FADD F3, F3, F5             ; zx = zx^2 - zy^2 + cx
    ADD R4, R4, #1
    BR L
E:
    JOIN
    LDK R6, #23
    ADD R6, R6, R4
    ADD R6, R6, R4
    LD R8, [R6], @g             ; the colour of n, twice
    LDK R9, #21
    ADD R9, R9, R1
    ADD R9, R9, R1
    ST [R9], R8, @g
    ADD R9, R9, #1024
    ST [R9], R8, @g
    EXIT
