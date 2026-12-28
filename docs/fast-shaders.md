# What makes a shader short on this core

Lessons from taking the toon shader from 243 to 120 instructions (87 of them by the texture unit's bilinear texels, `TEX.L`) and the vertex shader from 631 to 424, written so that they can be used elsewhere: in hand-written programs, in `tools/shc`, on the 20K board. The compiler (`tools/shc`) does all of this by itself; the names in brackets are where.

**First of all: count what a warp runs.** Where the warps keep the core busy, a pixel's time is the number of its instructions, and nothing else helped as much as having fewer. Where they wait (vertices: matrices from the SDRAM), fewer instructions help less; look at a trace before.

## What it was worth

Measured in simulation, no pixel different from the model; the circuits are unchanged.

| | before | after |
|---|---|---|
| 138K, 32 threads, toon with `TEX.L`, whole MMD frame, pixels | 156 instructions, 411,936 cycles | 120, 328,992 |
| 20K (`I32=1`, 4 threads), toon from memory, a quarter of the MMD frame's triangles, pixels | 224 instructions, 1,231,152 cycles | 185, 1,052,592 |
| 20K, the undivided MMD frame, pixels: toon from memory against `cel3d` (`TEX`, `SHADE`; nearest texels, a map of 52 x 56, a fixed tint) | 184 instructions, 3,727,824 cycles | 33, 1,056,624 |
| Vertex shader, instructions a warp of 4 runs (20K, the frame's vertices: 2.13M -> 1.57M cycles, measured by the 20K side) | 605 | 389 |

## Rules

| # | Rule | Where it applies |
|---|---|---|
| 1 | Let the cut to an integer do the clamping | colours, depth, clamped texture coordinates |
| 2 | Put every constant factor into the last multiply-add | colours, depth, scaled inputs |
| 3 | What is the same for a launch is the driver's, what is the same for a triangle is the setup's | everything |
| 4 | A constant that a condition puts in place is chosen after packing | discards, highlights, debug colours |
| 5 | Keep a texel packed as long as all its channels get the same factor | toon light, shadow |
| 6 | Take a channel by its place, not by its value | 5-6-5 texels |
| 7 | One integer product can be a place and the way to the next one | linear filters |
| 8 | A mask instead of a subtraction, where the driver can align | the four pixels' own memory |
| 9 | Compare the way round that has the number in rt | conditions, branches |
| 10 | Write short loops out | bone matrices, small filters |
| 11 | Give the pictures' sizes when the program is made | every lookup in memory |
| 12 | Fold the small leftovers | discards, comparisons, sums |
| 13 | Order the instructions last | everything |
| 24 | Skip what a dark quad does not need, with a vote of the whole warp | cel shaders, shadow maps, 4 threads |
| 25 | Three rows of the matrix are enough | skinned vertices |
| 16 | A comparison is a sign: let the setup subtract, and keep the sign | light thresholds, shadow maps |

### 1. The cut to an integer clamps for nothing

`FCVTI` and `FMAI` stop at -32768 and 32767. Put 0 .. 1 onto that whole range and `min(max(x, 0), 1)` disappears (4 instructions, and 2 numbers in registers):

```
FMAI  R0, Fx, Fb, #a        ; a = 65536 s, b = -32768: 0 .. 1 becomes -32768 .. 32767, stopped at both ends
XOR   R0, R0, #32768        ; 0 .. 65535 (for the depth: EMITRZ does it)
```

The same holds for a clamped texture coordinate, if the ends of the range are the middles of the first and the last texel (rule 7). [`rt.h` `two<CLAMP>`, `k138.py` `SAT`, `DEPTH`]

### 2. Constant factors go into the last multiply-add

`t / 31 * light * tint * 63488 - 31744` has two constants in it. Multiplied together at compile time they cost nothing, as an `FMAI` multiplies anyway. If a triangle's plane goes straight into such an `FMAI`, the setup can store the plane already multiplied (rule 3), and the multiplication is gone too. Rounding differs in the last bit; allow for it in the test. [`packed` `channel`, `scaled`]

### 3. Work out once what is the same for all

- For a launch: sizes, 1 / size, products of uniforms, a word of a uniform buffer: a slot, c[16] .. c[31]. Look at multiply-adds too: clang makes them out of `a * b + c`, and they were missed at first.
- For a triangle: an array indexed by a flat input, planes times a factor.
- Count the numbers as well: an FP instruction takes no number, so each one is a `MOV`. A slot that saves two `MOV`s is worth as much as one that saves two products. [`hoist`, `derive`]

### 4. Choose constants after packing

`c ? pink : colour` is three `CMOV`s on the channels, one on the packed colour. [`packed` `late`]

### 5. Stay packed

A 5-6-5 texel times one number for all channels: one integer product with the fields spread out, or `SHADE` where the factor is (3/4, 5/8, 5/8), or shifts for k/32 with one or two bits. Unpacking, three products and packing cost more than 20. The packed ways cut downwards: up to 2 steps of a channel off. [`packed` `texel`, `shade`]

### 6. A channel by its place

When the factors do differ, do not shift a channel down to 0 .. 31: leave it at the top of 16 bits, where the packing wants it.

```
AND   R1, Rt, #63488        ; red * 2048
FCVTU F1, R1
FMAI  R1, F1, Fh, #tint     ; no constant factor is left, so the tint itself is the FMAI's factor
```

Blue is one `SHL` by 11 (`FCVTU` reads the low 16 bits only, so no mask).

### 7. One product: the texel and the way to the next

For a side of n texels, clamped: r = 0 .. 65535 from the middle of the first texel to that of the last (rule 1), p = r * (n - 1). The texel is `p >> 16`, and `FCVTU` of p is the way to the next one in 1/65536. That replaces `floor`, a subtraction, the clamping and the half texel. 1/65536 of the picture is exact enough: the 18-bit numbers have no more at the far end.

A repeated coordinate, the side a known power of 2 up to 256: take the nearest whole number away (u - near(u) is -1/2 .. 1/2), then add 3 * 2^16 to it times 256 n, less 128 for the half texel. The number's bits from 6 on are the place in 1/256 texel: the texel is `SHR 14` and a mask, the way to the next `SHR 6` and 255. 15 instructions fewer than a whole number and a rest for each axis. [`two<REPEAT>`, `FIX`]

A repeated coordinate for the texture unit: add 3 * 2^16 and the number's own bits are the place in 16ths of a texel (`PLACE`).

### 8. Align and mask

A thread finds the memory of the first of its four pixels by `AND` with -4 * (bytes a thread), instead of `AND`, `MUL`, `SUB`. The driver has to keep the start to a multiple of that; write such a demand down.

### 9. The number belongs in rt

`0 < x` needs a register for the 0, `x <= 0` with the branch's ways exchanged does not. (NaN goes the other way then. The core's comparisons do not know it anyway.)

### 10. Loops with few turns

Written out, the counters and the address sums go, and what the turns share is made once. Stop at about 900 instructions: a program has 1,024, and one that is longer than the instruction cache pays for it. The program gets longer although a warp runs less of it, so compare what is run, not its length.

### 11. Say what is known

The pictures' sizes in the pipeline's state (`"size"`) take 30 instructions from the toon with its textures in memory, 5 where only the shadow map is there: the row's length becomes a shift, the next row an offset in the `LD`, the repeat a mask.

### 12. Small ones that every shader has

- `x * k < n` with two numbers is `x < n / k`.
- A discard that is decided once, at the start, needs no flag: the condition itself chooses the depth 0xFFFF, or 0x7FFF before `EMITRZ` turns it.
- Two of four channels (`t & 0xff00ff`, weighted) come from the others: the weighted sum of the whole words, less the other two channels' sum << 8.
- `x + 0` goes if signed zeros do not matter (`-fno-signed-zeros`): a sum that starts at 0 pays for its first term otherwise.
- A copy of a register that the launch fills (F0, F1) is one register with it.

### 13. Then order them

`sim/sched32.py` (branches `tang-console-138k`, `spirv-20k`) orders each block so that a warp rarely waits for its own results: 369,312 -> 345,408 cycles for the 127 instructions. After that the core issues an instruction in nearly every cycle, so only fewer instructions help.

### 14. A corner's work belongs to the vertex

The program that makes the triangles' numbers reads four corners a pair and works out the same for each: 1 / w, the place on the screen, every output / w. The model has 1.9 vertices a pair, not 4. With `"screen"` in the vertex shader's state (tools/shc/tocpp.py) the vertex's record has them: that program 500 -> 409 instructions, the vertex shader 453 -> 472.

A difference of two 16-bit integers that is wanted as a float: float(a) - float(b), one conversion for each corner, not 4 instructions for each difference (`apart`).

On the 20K this brought only 3% of that stage and 0.7% of the frame: see below.

### 15. Look first at what the stage waits for

20K, busy, per cent of the cycles (`XPX=-DMON`, an eighth of the frame, before rule 14):

| | vertices | triangles' numbers | pixels |
|---|---|---|---|
| an instruction is issued | 27 | 22 | 75 |
| FP lanes | 29 | 19 | 53 |
| data memory | 56 | 75 | 40 |

Fewer instructions make pixels faster nearly one for one. The triangles' program writes 62 words a pair, each lane to a line of its own, and the memory takes one lane's word at a time: there only fewer accesses help.

### 16. A comparison is a sign

`light < limit` was FMAC, FMA, LDK, CMPF.lt, and a shift for `SHADE`: 5. The setup can store the plane of (light - limit) * 2^30 instead: FMAC, FMAI, and bit 15 of the result is the answer (FMAI stops at the ends of 16 bits, so the size does not matter). 2 instructions.

With perspective, a / w < c is a / w - c / w < 0 times a w that is never negative: the setup stores the plane of (a - c) / w, and the pixel neither divides nor multiplies. That pays wherever a corrected input is only compared.

`SHADE` looks at bit 15 only, so a condition for it need never become 0 or 1: a comparison of two numbers in 0 .. 32767 (a texel of the shadow map, the depth) is a `SUB`, and `or`, `and`, `not` work on the signs. [`scaled`, `signs`]

Together with a plane's three numbers kept off the gap between t[15] and t[16]: `cel.frag` 14 -> 11 instructions (by hand 12), `celshadow.frag` 24 -> 20 (by hand 21).

### 17. Work once a matrix, not once a vertex

A dance frame has 5036 vertices but 369 (bone, bone, weight) combinations, and a resting pose has 1. `palette.comp` blends the two bones and multiplies the result by view-projection, shadow and light, once a combination (307 instructions); `skinned.vert` reads one finished matrix: 472 -> 136 instructions with the rules below.

It changes one meaning: the light is normalized by the matrix's mean length, not for each normal. For bones that turn and move that is the same number; where two bones are blended it differs a little.

Sort the vertices by matrix, but only within a short window (64 here): a line of the cache then serves neighbours, and the triangles still find their corners close together. Matrix words read, the dance frame: 85.7k -> 59.9k. A window of 128 reads fewer still (56.9k), but the triangles' program then misses more (10.9k instead of 8.8k lines).

### 18. Leave out what the next stage does not read

`spv.link(fs, size)` looks at the pixel shader and gives the vertex shader's state: outputs that nobody reads are not written (`reads`), and factors and constant summands that the setup would apply to three corners are applied once a vertex (`scaled`).

With a plain perspective projection z / w = a + b / w, with the same a and b for the whole frame. `link(.., depth=True)` drops the depth from the record and the setup makes it from 1 / w. It saved a word a vertex, and with it the second cache line: 9 words -> 8; with the window of 64 instead of 128 vertices (rule 17), setup 665k -> 573k cycles. Not for an orthographic projection, nor where a vertex shader writes a depth of its own.

### 19. Let the DMA carry whole records

The data memory answers one lane's word at a time. On the 20K a vertex is now fetched into a slot of the shared memory by the DMA (8 words), and its record goes back the same way: the warps wait for the SDRAM only for the matrices. The program has to store the word that marks the record as finished last, and to read nothing of the vertex after its first store (`"record": {"stride": .., "done": (word, value)}`).

### 20. Look at the gaps between launches

Before, 6 registers and 16 constants went over SPI for each launch: about 15,600 cycles in which nothing ran, 500k a frame. Fewer and larger launches (1008 vertices, 512 pairs), and a list in memory that carries the constants (the 20K side's work), leave about 1,900.

### 21. What the next stage reads stays on the chip

The triangles' stage took 603k cycles, and an eighth of the dance frame showed why: in a third of them the data memory waited for a vertex's line from the SDRAM, and it does one thing at a time. Making the program shorter (407 -> 390 instructions) and its reads fewer (32 vertex words a pair -> 23) gave 1%.

The hand-written frame never had that wait: the texture cache's block RAM is idle while kernels run and holds the vertices (4096 halfwords, a ring). The SPIR-V frame now does the same: vertex and triangle launches in turn, the vertices along the mesh (reverse Cuthill-McKee), never more of them ahead than the ring holds. 14 turns for 5,036 vertices with records of 5 words.
That needs short records, so rule 18 goes further: 9 words -> 8 -> 5.

First measure what a stage waits for, then choose what to shorten. That was rule 15 already; the 1% above is what forgetting it costs.

### 22. A linear function of the place needs no corners

The place in a shadow map is a matrix times the place in the world. Divided by w it is c + cx x + cy y + cw / w, with the same four numbers for every triangle of the launch (x, y on the screen). So the vertex shader does not write it, and the setup makes its three planes from the plane of 1 / w: 25 instructions and 4 reads a plane -> about 8, no reads.
In `spv.link` and the setup: `affine`. The driver cannot see this from the shaders, the application has to say it. It holds for any output that is a matrix times the world position: shadow maps, fog by height, projected textures. Of 230,400 colour values in a quarter of the frame 17 changed.

### 23. MIN and MAX

The core has them, for signed 16-bit numbers, one instruction instead of three; the compiler uses them where it can see that both operands fit (`MIN16`, `MAX16`), as for a box around corners. They read the lower halves, so x and y packed in a word need no unpacking for x. The upper half of the result is what both operands have there (AND), not 0.

### 24. A quad that is dark anyway needs no shadow

A cel shader is dark where the light does not reach or where the shadow map says so. In the 640 x 480 dance frame 58% of the quads are dark in all four pixels by the light alone; working out the place in the shadow map and reading it (11 of 20 instructions) is for nothing there.
On a core whose warp is one quad (4 threads) the compiler makes two ends of such a shader: the first test, a vote, then either the rest or a short end without the other tests. It is done by itself where a condition is an OR and one part of it spares at least 6 instructions (`SKIPDARK=0` turns it off).

What the branch is made of matters more than what it skips:
- `BNZ`, `BZ` and `JOIN` wait until all the warp has on its way is back, a texel too, and stop the prefetch. With them the gain was a third of what it could be.
- `CMP rs, R31` and `BRp` (`VOTE`, `BRALL`) wait for nothing but the comparison: bit 15 of rs is set in all four threads, or not. The whole warp goes one way, so there is nothing to join. The comparison has to stand some instructions before the branch, else the hidden wait eats the gain (`LVOTE` in the 20K side's `sched32.py`).

### 25. The vertex works with x, y and w; the rest follows

z of a perspective projection is a function of w, and a place in a shadow map is a linear function of clip x, y, w and 1 (rule 22, seen from the vertex). So a finished matrix needs 3 rows and the light: 64 bytes instead of 128 (`palette64.comp`, `skinned64.vert`), fewer loads for each vertex and less than two thirds of the matrices' program.
`spv.link` gives an `affine` output that the pixel shader takes without perspective to the vertex shader: x a + y b + w c + d, four floats from the constant memory at `state["screen"]["clip"][key]`, the pixel shader's scale and summand already in them.
Also: the pixel shader's factor moves through a clamp (`max(x a, b) p` is `max(x (a p), b p)` for a power of 2), and the plane of 1 / w is not stored where no input is perspective-correct.

### 26. Only the bits that somebody reads

`(x << 16) >> 16` before a store of the lower half, a mask before `FCVTS`, a sign brought down before `MIN16`: all for bits that the next instruction does not look at. The compiler asks each reader which bits it reads and drops what only changes others. For both languages [`bits.py`].
Mind the other side: `BNZ`, `BZ` and `CMOV` read bit 0 and nothing else. `if (x & 6)` needs a comparison, `if (x & 1)` needs none.

### 27. A number once, not in every block

A constant that several blocks want is one `MOV` at the start, if a register can be spared for so long: `blur` 211 -> 203 instructions, `toon.frag` 277 -> 274 together with copies made before the branch. Both are tried, the shorter program is taken.

### What 17 to 20 are worth

20K in simulation, the undivided MMD frame, `cel3d`, cycles; no pixel, record or vertex different from the model. The circuit with the launch list, `FMULI` and the DMA for vertices has not been synthesized yet, and sending the bones to the board is not counted.

| | matrices + vertices | triangles' numbers | pixels | frame | at 63 MHz |
|---|---|---|---|---|---|
| before, resting pose | | | | 3.03M | 21 fps |
| launch list and `FMULI` only (20K side) | 0.87M | 0.58M | 0.88M | 2.34M | 27 fps |
| all, resting pose | 209k | 573k | 879k | 1,690,459 | 37 fps |
| all, a dance frame (125 bones, 369 matrices) | 409k | 603k | 976k | 2,017,051 | 31 fps |

### What 21 to 23 are worth

The same frames on top of the 20K side's shorter walk through the y table (2138b7f). Simulated from the sources, 0 mismatches; this circuit (32-bit loads and stores in the vertex memory) has not been synthesized.

| | matrices, vertices and triangles' numbers | pixels | frame | at 63 MHz |
|---|---|---|---|---|
| resting pose, before | 782k | | 1.65M | 38 fps |
| resting pose, after | 516k | 853k | 1,398,331 | 45 fps |
| dance frame, before | 1,012k | 925k | 1,965,931 | 32 fps |
| dance frame, after | 693k | 921k | 1,643,419 | 38 fps |

The vertex shader has 94 instructions now (136), the triangles' program 390 (419).

### What 24 and 25 are worth

The dance frame at 640 x 480 on the 20K (63 MHz), back faces left out, simulated from the sources of 0d832f0 and the 20K side's work of that day; no pixel, record or matrix different from the model. Not run on the board. The 20K side's part of it, against its 52f561c: `tools/shc/20k/palette64.patch`.

| | matrices, vertices and triangles' numbers | pixels | frame | at 63 MHz |
|---|---|---|---|---|
| `celshadow`, before | 797k | 1,302,720 | 2,122,475 | 29.7 fps |
| `celshadow`, rule 24 | 795k | 1,155,984 | 1,977,915 | 31.9 fps |
| `celshadow`, 24 and 25 | 652k | 1,155,984 | 1,834,203 | 34.3 fps |
| `cel3d`, rule 25 only | 600k | 1,807,152 | 2,435,851 | 25.9 fps |
| `cel3d`, 24 and 25 | 600k | 1,608,576 | 2,240,171 | 28.1 fps |

Instructions, `celshadow`: matrices 307 -> 197, vertex 121 -> 110, triangles' numbers 422 -> 378. Rule 25 changes 2 of the 107,099 pixels drawn (rounding).

## What did not pay

- Twelve instructions fewer in the test for empty pairs and the nearest depth, bought with one more constant from memory (390 -> 387): 0.7% slower in that stage. Taken back.

- Depths first, colours second (138K, 32 threads): slower for the short toon shaders, better only from about 100 instructions a pixel. The triangles go by twice.
- Filtering a shadow with 8-bit integer weights instead of floating point: about 3 instructions fewer on paper, a coarser shadow edge. Not done.

## How to look for more

1. Print the assembly (`python3 tools/shc/shc.py`) and mark every `MOV` of a number, every shift followed by a mask, every compare-and-choose pair.
2. For each ask: could the instruction after it do that for nothing? Could the driver?
3. Test the change against a reference that works by itself (`test.py`), on the core (`circuit.py`), then on a whole frame: an estimate in instructions is not a result in cycles.
