; toon.cpp: with SHADOW=1: a pixel of the map of depths
; python3 tools/shc/shc.py shaders/toon.cpp -f toon_light_ps -o syn/host/mcu/demos/toon_light_ps.s
    FMAC F0, F0, #1
    FMAI R0, F1, F0, #2
    EMITRZ R0, R0
