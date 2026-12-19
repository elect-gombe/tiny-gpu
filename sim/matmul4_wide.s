; 4x4 matmul, 16 threads, 16-bit data. A at 0, B at 16, C at 32.
; Uses registers above R15 to exercise the 32-entry register file.
    MUL R0, %blockIdx, %blockDim
    ADD R0, R0, %threadIdx        ; i
    CONST R20, #1                 ; increment
    CONST R21, #4                 ; N
    CONST R22, #0                 ; baseA
    CONST R23, #16                ; baseB
    CONST R24, #32                ; baseC
    DIV R25, R0, R21              ; row
    MUL R26, R25, R21
    SUB R26, R0, R26              ; col
    CONST R27, #0                 ; acc
    CONST R28, #0                 ; k
LOOP:
    MUL R16, R25, R21
    ADD R16, R16, R28
    ADD R16, R16, R22             ; addr A[row][k]
    LDR R16, R16
    MUL R17, R28, R21
    ADD R17, R17, R26
    ADD R17, R17, R23             ; addr B[k][col]
    LDR R17, R17
    MUL R18, R16, R17
    ADD R27, R27, R18             ; acc += A*B
    ADD R28, R28, R20             ; k++
    CMP R28, R21
    BRn LOOP                      ; same flag use as the original kernels
    ADD R19, R24, R0
    STR R19, R27
    RET
