; The demo's pixel shader (docs/gpu-guide.md): flat colour, depth from the triangle's plane.
; The warp starts with F0, F1 = the pixel centre minus the triangle's first vertex, in 1/16 pixel.
; t[0] .. t[2]: depth - 32768 at that vertex, its step in x, in y (float); t[3]: the RGB565 colour
    FMAC F2, F0, #1            ; t[1] * dx + t[0]
    FMAI R4, F1, F2, #2        ; int16(t[2] * dy + F2)
    LDK R5, #3
    EMITRZ R5, R4              ; colour, depth (top bit inverted: 0 .. 65535); the warp ends
