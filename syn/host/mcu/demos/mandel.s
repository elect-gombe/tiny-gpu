; julia.cpp with MANDEL: thread i draws pixel i of one row of the Mandelbrot set, at most 128 turns
; C[16] -160.0, C[17] the step from pixel to pixel, C[18] the row from the middle, C[19] C[20] the middle, C[22] 4.0; as integers: C[21] the row's address in the frame,
; C[23] the colours (16-bit halves)
    MUL R1, R29, #4
    ADD R1, R1, R31             ; i
    MOV R2, #0
    FCVTU F0, R2
    MOV R2, #1
    FCVTU F1, R2
    FCVTU F2, R1
    FMA F3, F1, F2, #16         ; i - 160
    FMA F3, F3, F0, #17
    FMA F3, F1, F3, #19         ; zx = (i - 160) * step + middle: the pixel is z's first value and c
    FMA F4, F1, F0, #18
    FMA F4, F4, F0, #17
    FMA F4, F1, F4, #20         ; zy
    FADD F5, F3, F0             ; cx
    FADD F6, F4, F0             ; cy
    FMA F7, F1, F0, #22
    ; the points of the big heart and of the round bulb left of it never leave: n = 128 at once, without the turns
    MOV R9, #4
    FCVTU F8, R9
    FRCP F8, F8                 ; 1/4
    FSUB F9, F3, F8             ; x - 1/4
    FMUL F10, F4, F4            ; y^2
    FMUL F11, F9, F9
    FADD F11, F11, F10          ; q
    FADD F12, F11, F9
    FMUL F12, F12, F11          ; q (q + x - 1/4)
    FMUL F13, F10, F8
    CMPF.le R10, F12, F13       ; the heart
    FADD F9, F3, F1
    FMUL F9, F9, F9
    FADD F9, F9, F10            ; (x + 1)^2 + y^2
    FMUL F11, F8, F8
    CMPF.le R11, F9, F11        ; the bulb
    OR R10, R10, R11
    MOV R4, #0                  ; n
    MOV R9, #128
    CMOV R4, R10, R9
L:
    FMUL F8, F3, F3
    FMUL F9, F4, F4
    FADD F10, F8, F9
    CMPF.le R6, F10, F7
    CMP.lt R7, R4, #128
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
