; toon.cpp: a pixel
; python3 tools/shc/shc.py shaders/toon.cpp -f toon_ps -o syn/host/mcu/demos/toon_ps.s
    FMAC F4, F0, #4
    FMAC F3, F0, #7
    FMAC F2, F0, #10
    FMAI R0, F1, F4, #5
    FMAI R1, F1, F3, #8
    FMAI R2, F1, F2, #11
    FMAC F0, F0, #1
    TEX R0, R0, R1
    FMAI R1, F1, F0, #2
    SHADE R0, R0, R2
    EMITRZ R0, R1
