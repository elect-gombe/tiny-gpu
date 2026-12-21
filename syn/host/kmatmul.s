; 4x4 matmul over SPI-loaded data, 16 threads, no DIV (row = i >> 2, col = i & 3).
; A at 0, B at 16 (data words); C at 0x830 and C + 1 at 0x30 (same cache index, other tag).
    MUL R0, %blockIdx, %blockDim
    ADD R0, R0, %threadIdx        ; i
    CONST R20, #1
    CONST R21, #4
    CONST R22, #0                 ; baseA
    CONST R23, #16                ; baseB
    CONST R24, #2096              ; baseC = 0x830
    CONST R1, #2
    CONST R2, #3
    SHR R25, R0, R1               ; row
    AND R26, R0, R2               ; col
    CONST R27, #0                 ; acc
    CONST R28, #0                 ; k
LOOP:
    MUL R16, R25, R21
    ADD R16, R16, R28
    ADD R16, R16, R22
    LDR R16, R16
    MUL R17, R28, R21
    ADD R17, R17, R26
    ADD R17, R17, R23
    LDR R17, R17
    MUL R18, R16, R17
    ADD R27, R27, R18
    ADD R28, R28, R20
    CMP R28, R21
    BRn LOOP
    ADD R19, R24, R0
    STR R19, R27
    CONST R3, #48                 ; 0x30
    ADD R19, R3, R0
    ADD R27, R27, R20
    STR R19, R27
    RET
