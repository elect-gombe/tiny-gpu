# What makes a shader short on this core

Lessons from taking the toon shader from 243 to 127 instructions (87 of them by the texture unit's bilinear texels, `TEX.L`) and the vertex shader from 631 to 424, written so that they can be used elsewhere: in hand-written programs, in `tools/shc`, on the 20K board. The compiler (`tools/spv`) does all of this by itself; the names in brackets are where.

**First of all: count what a warp runs.** Where the warps keep the core busy, a pixel's time is the number of its instructions, and nothing else helped as much as having fewer. Where they wait (vertices: matrices from the SDRAM), fewer instructions help less; look at a trace before.

## What it was worth

Measured in simulation, no pixel different from the model; the circuits are unchanged.

| | before | after |
|---|---|---|
| 138K, 32 threads, toon with `TEX.L`, whole MMD frame, pixels | 156 instructions, 411,936 cycles | 127, 345,408 |
| 20K (`I32=1`, 4 threads), toon from memory, a quarter of the MMD frame's triangles, pixels | 224 instructions, 1,231,152 cycles | 202, 1,146,768 |
| Vertex shader, instructions a warp of 4 runs (cycles on a whole system not measured) | 605 | 406 |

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

A repeated coordinate for the texture unit: add 3 * 2^16 and the number's own bits are the place in 16ths of a texel (`PLACE`).

### 8. Align and mask

A thread finds the memory of the first of its four pixels by `AND` with -4 * (bytes a thread), instead of `AND`, `MUL`, `SUB`. The driver has to keep the start to a multiple of that; write such a demand down.

### 9. The number belongs in rt

`0 < x` needs a register for the 0, `x <= 0` with the branch's ways exchanged does not. (NaN goes the other way then. The core's comparisons do not know it anyway.)

### 10. Loops with few turns

Written out, the counters and the address sums go, and what the turns share is made once. Stop at about 900 instructions: a program has 1,024, and one that is longer than the instruction cache pays for it. The program gets longer although a warp runs less of it, so compare what is run, not its length.

## What did not pay

- Depths first, colours second (138K, 32 threads): slower for the short toon shaders, better only from about 100 instructions a pixel. The triangles go by twice.
- Filtering a shadow with 8-bit integer weights instead of floating point: about 3 instructions fewer on paper, a coarser shadow edge. Not done.

## How to look for more

1. Print the assembly (`python3 tools/spv/spv.py`) and mark every `MOV` of a number, every shift followed by a mask, every compare-and-choose pair.
2. For each ask: could the instruction after it do that for nothing? Could the driver?
3. Test the change against a reference that works by itself (`test.py`), on the core (`circuit.py`), then on a whole frame: an estimate in instructions is not a result in cycles.
