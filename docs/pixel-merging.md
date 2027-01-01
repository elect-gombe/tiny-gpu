# Two quads in the same four lanes (138K)

`QMG` of `top_ddr.sv` (0 as it comes: the circuit is then the same as without it; 1 .. 6: on, the number of cycles without new quads after which a waiting quad goes on alone; 3 is the value that was tested most). For `TILE`, 16 lanes. Bit 26 of 0xF800061C says that the circuit has it.

Behind the early depth test a quad has only 2.3 to 2.7 pixels. Two quads of one triangle that leave each other room go to the lanes as one: fewer warps for the same picture.

**What a program sees.** Every lane still gets its own x, y (R2, R3, F0, F1) and mask. But lanes beside each other may be pixels far apart. A program that looks at its neighbours (`fwidth`, `dFdx`, `dFdy`) gets wrong values from them. For such a program CTRL's bit 6 (word 8 of its pass in the list, host register 0) stops it: 0x40 beside what is there. Each pass of a group has its own. A circuit without `QMG` does not look at the bit, so software can always set it.

**How it is made** (`raster_x.sv`, `mg`, `mgq`, `mgf`, `mgo`):

- One quad waits (`oq`). The up to two quads of a cycle are compared with it and with each other; same triangle and masks that do not meet are enough, in one of four ways: as it is, or the second quad turned over left to right, top to bottom, or both (lane = place ^ v). Which pair fits is worked out a cycle ahead, from the early depth test's answer, for every quad that may be waiting then.
- A second quad brings 16 bits: its column and row of quads in the tile, the lanes it has, v. They go through a queue beside the quads' one into a small memory for each warp, and into one for each entry of EMIT's queue.
- Its x and y as FP32 come from the same two converters a quad: for a warp that has a second quad, F0 and F1 take one cycle more each. The distance to the first quad's place is added before the converter.
- The colour and depth buffers take the two quads in two cycles, each at its own place, its pixels turned back.
- Order: a second quad moves only past quads of its own triangle.

Gowin's synthesis with the settings of f83, `QMG` = 3 against 0 (both with `P4` = 1): LUT 69,982 -> 71,646, FF 46,584 -> 47,409, SSRAM 1,621 -> 1,654, block RAMs and DSP the same. Deepest path 14 levels as before, 12 at most in the rasterizer (before: 13). Not placed, not on the board.
