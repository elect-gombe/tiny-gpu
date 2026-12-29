; shaders/demos/knot.cpp: knot_ps
; python3 tools/shc/shc.py shaders/demos/knot.cpp -f knot_ps -o syn/host/mcu/demos/knot_ps.s
    FMAC F3, F0, #7
    FMAC F2, F0, #4
    FMAC F0, F0, #1
    FMAI R2, F1, F3, #8
    FMAI R0, F1, F2, #5
    FMAI R1, F1, F0, #2
    TEX R0, R0, R2
    EMITRZ R0, R1
