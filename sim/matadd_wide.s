; C[i] = A[i] + B[i], 8 threads, 16-bit data. A at 0, B at 8, C at 16.
    MUL R0, %blockIdx, %blockDim
    ADD R0, R0, %threadIdx        ; i
    CONST R1, #0                  ; baseA
    CONST R2, #8                  ; baseB
    CONST R3, #16                 ; baseC
    ADD R4, R1, R0
    LDR R4, R4                    ; A[i]
    ADD R5, R2, R0
    LDR R5, R5                    ; B[i]
    ADD R6, R4, R5
    ADD R7, R3, R0
    STR R7, R6                    ; C[i]
    RET
