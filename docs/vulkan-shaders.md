# Vulkan shaders (tools/spv)

SPIR-V -> C++ (`tocpp.py`, `rt.h`) -> clang -O2 (32-bit target) -> LLVM IR -> `core32.py` -> assembly for a core **with 32-bit integer registers**.

Programs for `--target 138k` run on two circuits, in simulation with every pixel compared: the 138K core (branch `tang-console-138k`) and the 20K board's with `I32=1` (branch `spirv-20k`). The full instruction list below (`--target full`) is still an assumption: only `sim32.py` runs it, which gives results, not times. What makes a shader short: [fast-shaders.md](fast-shaders.md).
Today's core, `tools/shc` and the MMD shaders are not touched. For programs written in C++ for the 20K's 32-bit core: [shader-compiler-32.md](shader-compiler-32.md) (`tools/shc32`), which shares the registers and words of this one.

```bash
python3 tools/spv/spv.py tools/spv/shaders/collatz.comp.spvasm -v     # assembly; to stderr what a driver needs. --cpp, --ir: the steps between
python3 tools/spv/spv.py shader.spv -s state.json                     # a binary from glslang, dxc ...; what the pipeline knows (below)
python3 tools/spv/test.py                                             # every operation, whole shaders, random programs against Python, for both targets: about 20 s
```

It needs clang (Apple's is enough) and numpy for the tests. `.spvasm` is the text that `spirv-dis` writes; `spirv.py` assembles it, so the tests need neither glslang nor SPIRV-Tools.
The files in `tools/spv/shaders` are written by hand in the form glslang gives (GLSL in the comments). **Output of a real glslang has not been tried yet.**

## What it takes

| | |
|---|---|
| Stages | vertex, fragment, compute; one entry point; specialization constants |
| Types | bool, 32-bit int / uint / float, vectors, matrices, arrays, structs |
| Memory | uniform and storage buffers (offsets, strides, row and column major), push constants, `shared`, private, arrays of descriptors, `buffer.length()` |
| Control flow | everything structured: if, switch with fall-through, loops with break and continue, return anywhere, functions, `discard`, demote; each thread goes its own way |
| Compute | barriers, atomics on buffers and `shared` |
| Numbers | the integer and float operations of the core, bit fields, GLSL.std.450 but `double` and interpolateAt... |
| Images | 2D, one level: `texture`, `textureLod`, `textureProj`, `textureOffset`, `textureGather`, `texelFetch`, shadow samplers (with the 4 comparisons filtered); storage images rgba8, r32f, r32i, r32ui: load, store, size |
| Fragment | interpolation with perspective, linear, flat; `dFdx`, `dFdy`, `fwidth`; `gl_FragCoord`, `gl_FragDepth`, one colour output (rgba8 or rgb565) |

Refused with a message: 8, 16, 64-bit types, geometry and tessellation, subgroups, cube, 3D, array and multisampled images, mipmaps' levels (all lookups use level 0), several colour outputs, variable pointers, images as function arguments.
Bounds are not checked (`robustBufferAccess`).

## The state a pipeline knows

`compile(module, state)`; all of it optional. JSON for `-s`:

```json
{"entry": "main", "spec": {"3": 4}, "color": "rgba8",
 "vertex": {"0": {"binding": 0, "stride": 20, "offset": 0, "format": "rgb32f"}, "1": {"binding": 0, "stride": 20, "offset": 12, "format": "rg16", "rate": "vertex"}},
 "images": {"1,0": {"filter": "linear", "wrap": "repeat", "format": "rgba8"}}}
```

Vertices are fetched, colours packed and textures filtered by ordinary instructions, so all that is part of the program. A driver compiles when the pipeline is made.
Vulkan has filter and wrap in the descriptor (but for immutable samplers): a driver has to compile again when a sampler with other settings is bound.

## The core it assumes

- 32 integer registers `R` of 32 bits and 32 float registers `F` (`--regs 64`: 64 each). Threads of a warp: any number, quads of 4 for fragments.
- Instructions of 64 bits: one operand may be a 32-bit number, `c[byte]` (constant memory) or `t[word]` (the triangle's constants). `--target 138k` (below) has words for a part of them.
- At most two registers are read by an instruction, but `FMA`'s factor is one of those operands that are no register, as today. `CMOV` writes only where its condition holds, so it reads two as well; `CAS` reads three.

| | |
|---|---|
| `ADD SUB MUL MULHU MULHS AND OR XOR SHL SHR SAR MIN MAX MINU MAXU` | 32 bits; shifts use 5 bits of the count |
| `CMP.eq ne lt le ltu leu`, `CMPF.eq ne lt le nlt nle` | 1 or 0 into an integer register; `nlt`, `nle`: not less, true for NaN |
| `CMOV Rd, Rc, x`, `CMOV.F` | d = x in the threads where c is not 0 |
| `FADD FSUB FMUL FMIN FMAX FABS FNEG FRCP`, `FMA d, a, k, b` | a k + b, rounded twice as today |
| `ITOF UTOF FTOI FTOU FLOOR`, `BITS BITS.F` | FTOI cuts off, FLOOR rounds down, both to an integer; the bits from one kind of register to the other |
| `LD ST ATOM.op CAS` `[R + #n]`, `@g @s @p` | byte addresses of words: global, shared by the work group, the thread's own (arrays, spilled registers) |
| `LDC [R + #n]` | constant memory at a place only known at run time |
| `TEXEL d, x, y, c[k]` | the image's texel, 32 bits; k: its descriptor |
| `QUAD d, a, left / right / upper / lower` | a's value in another thread of the quad |
| `SR d, name` | group, local index, vertex, instance, address of the vertex's record, pixel ... |
| `BR L`, `BNZ R, L, J`, `BZ` | see below |
| `BARRIER KILL EMIT EXIT` | KILL: the thread writes nothing from here on, but goes on for its quad |

**Branches.** `BNZ R, L, J`: the threads with R != 0 go to L, the others on; they meet again at J (`-`: never). When all go one way it is an ordinary branch. When not, the core puts the two parts on a stack of (place, J, which threads),
runs the upper one until it is at J, then the next. If the entry on top ends at the same J already, it is replaced, so a loop that threads leave one after the other needs one level, not one a turn.
The compiler finds J (the nearest block that every way out goes through); it needs to know nothing else, not even which values differ between threads. The deepest stack in 150 random programs with 3 levels of nesting: 7.

**What is new against today's core**: 32-bit integer registers and arithmetic, comparisons other than equality and into a register, `CMOV`, the stack of branches, the 32-bit address space with atomics, `QUAD`, wider constants in instructions.
Deliberately not asked for: units for division, square root, sine, logarithm, filtering, wrapping, blending or vertex formats. They cost instructions instead: a 32-bit division about 20, a filtered RGBA lookup about 130.

## The 138K core (`--target 138k`, `k138.py`)

The circuit is built in the branch `tang-console-138k`, in stages. This target writes only what that core will have. `python3 tools/spv/circuit.py` runs compiled operations on that core, simulated (`T138`: its folder, only read): every word of the memory against `sim32.py`; what needs an instruction without a word is left out.

- Registers: R0 .. R28 and F0 .. F31. R29: block, R30: threads of a warp, R31: thread.
- Words of the first stage (`--words` shows them): `[63:32]` number, `[31:28]` 6, `[27:23]` rd, `[22:18]` rs, `[17:13]` rt, `[12]` the number instead of rt, `[11:7]` operation, `[6] [5] [4]` rs, rt, rd is an F register, `[3:0]` wait number.
  Operations 0 .. 18: `ADD SUB AND OR XOR SHL SHR MUL MULHU CMP.eq CMP.lt CMP.ltu CMOV MOV CMPF.eq CMPF.lt CMPF.le LD ST`; the address of LD and ST is rs + number in 16-bit words, 23 bits (bit 22 set: the other 22 are a place in the whole memory, up to 8 MB; clear: 18 bits, the top two of them the region), so a byte address is halved first (a SHR for each address and block). CMOV looks at bit 0 of rs: what may be more than 0 or 1 is compared with 0 first. `BITS` is a MOV between the two kinds.
- Split up: `SAR` 3 instructions, `MULHS` 7, `MIN MAX FMIN FMAX` 3, `CMP.ne le leu` and `CMPF.ne nlt nle` 1 or 2 (none more before a branch), `FMA` 2 (rounded twice), "is it a number?" 2 or 3 on integers; `FABS`, `FNEG`: AND, XOR on an F register.
- A number or `c[k]`, `t[k]` as an operand of an FP instruction gets a MOV of its own, once a block.
- No word yet: atomics, `BARRIER` where a work group is not in one warp (else it needs none), which side of the triangle, the place in a point.
- Pixels, with ordinary instructions: one `EMITR` at the end (rgb565, depth 0 .. 65535); a discarded pixel gets the depth 0xFFFF, and in a shader with derivatives it goes on for its neighbours (`if (..) discard;`). Derivatives: each thread writes its number to its own memory and reads others' (one difference for the four pixels; `dFdxFine`: its own neighbour's). Texels: LD from rows of 32-bit words; linear filtering mixes with 8-bit parts (rgba8). A clamped coordinate becomes a 16-bit integer that stops at its ends (`FMAI`), times the side less 1: the texel above 16 bits, the way to the next one in them; an image of one row or column is followed by one of anything (read, but its part is 0). A pixel shader that writes to memory is refused: pixels outside the triangle would write too.
- A triangle has 12 numbers, t[0] .. t[11]. More (`info["tri_pointer"]`): t[0] .. t[10] are the first 11, t[11] is the address, in 16-bit words, of all of them in memory. `info["derived"]`: numbers after the inputs' that the triangle's setup looks up in the constant memory (an array indexed by a flat input). `tools/spv/export.py` writes `toon` out for a simulation with the rasterizer.
- `info["scaled"]`: (k, factor, summand), 32-bit floats: the setup stores the plane of numbers k .. k + 2 times the factor, the summand added to the first (`sim32.scaled`). The shader's cut to an integer is then part of its last FMA (`FMAI`); the depth's plane is such a one. The summand may be a word of the constant memory times a number (`("expr", "FMUL", ("c", byte), ("f", bits))`: a comparison with a uniform), and a fourth item `"w"` says that the summand is times 1 / w, whose plane is 3 .. 5 (a perspective-correct input): `sim32.scaled(info, numbers, constants)`.
- A plane of three numbers never starts at 15 (FMAC takes C[k] and C[k - 1], and t[16] is not next to t[15] there); a flat input may take that place.
- The raster unit's own texture (256 x 256 texels of 16 bits, `TEX`): an image with `"at": (x, y), "size": (w, h)` in the state is a part of it. The nearest texel only, `"wrap": "inside"` (the shader keeps to 0 .. 1; nothing clamps; a place is 8 bits and a sign, so an image lies in one half of the 256 texels each way, or is all of them: at 128 for coordinates 0 .. 1, at 0 for -1/2 .. 1/2), `"format"`: `rgb565`, or `d15` (depth * 32767; what it is compared with is in 0 .. 1 too) for `sampler2DShadow`. A texel that is only multiplied by a factor stays packed: `SHADE` for (3/4, 5/8, 5/8) chosen by a condition, shifts for a chosen k/32 with one or two bits, else one integer product; these cut downwards, up to 2 steps of a channel off.
- The whole of it with four texels blended (`TEX.L`, `tang-console-138k` from 248f842 on): `{"unit": True, "format": "rgb565", "filter": "linear", "wrap": "repeat", "size": (w, h)}`, the sides powers of 2 from 8 to 256; places in 1/16 texel. `toon` so: 120 instructions with 28 numbers a triangle and 16 threads or more, the shadow map's size given (else 125).
- A vertex shader's state may have `"screen": {"size": (w, h), "perspective": [(location, component), ..]}`: its record then starts with x and y on the screen (12.4, 16 bits each), z / w and 1 / w, and the outputs named are divided by w. No gl_Position in it. x and y are cut towards 0, so left of and above the screen a corner may be 1/16 pixel nearer.
- More of the vertex shader's state: `"reads": [(location, component), ..]`, only these outputs are written; `"screen"` may have `"scaled": {(location, component) or "z": (factor, summand)}` (32-bit floats as integers; done once a vertex, and marked `"scaled"` in `info["outputs"]`, so that the setup does not do it again) and `"depth": True` (no z / w in the record: the setup makes it from 1 / w, for perspective projections). `spv.link(fs, (w, h), depth)` makes all of it from a compiled pixel shader.
- `"record": {"stride": bytes, "done": (word, value)}`: records of a fixed size, and a store that comes after all others and marks the record as finished (for a DMA that waits for it).
- `palette.comp` and `skinned.vert`: skinning with one finished matrix for each combination of two bones and a weight. See rules 17 to 23 in `fast-shaders.md`.
- `spv.link(.., affine=[(location, component), ..])`: outputs that are a linear function of the place in the world; the vertex shader does not write them, the driver gives four numbers for each to the program that makes the triangles' numbers.
- `"release": (binding, byte, value)` in the vertex shader's state: a word in the vertex's input that is stored last of all (the memory may put the next vertex there).
- `MIN16`, `MAX16 rd, rs, rt` (the core's old words, sub-operations 10 and 11): signed, of the lower halves; the upper half of the result is the AND of the upper halves.
- `VOTE Rs` and `BRALL L` (the core's old words `CMP rs, R31` and `BRp`): the whole warp goes to L if bit 15 of Rs is set in all its threads. Used for pixel shaders with `threads=4` only (rule 24 in `fast-shaders.md`), off with `SKIPDARK=0`. `celshadow.frag` so: 24 words, 13 done in a dark quad and 22 in another (20 before); `cel3d.frag` with `FMULI`: 32, 18 and 30 (28).
- `palette64.comp` and `skinned64.vert`: the same skinning with 64 bytes a matrix (rule 25). `"screen": {"clip": {(location, component): byte}}`: such an output is x, y, w and 1 of gl_Position times four floats of the constant memory from that byte on; the shader need not write it. `spv.link` starts them at byte 64, behind the push constants.
- `"launch": [(set, binding) or byte, ..]` in a state: buffers whose address differs from launch to launch (a ring, a shared memory). Their addresses always get one of the slots c[16] .. c[31], which a launch brings along; if they do not fit, compiling fails. Without it a program that needs more constants than slots reads some from the constant memory, where such an address is another launch's or none's. The model gives both the same numbers and cannot show that: the 20K's `cel3d` frame stood still for it (the setup's last store, "record finished", went elsewhere).
- A state's `"size"` for an image in memory makes a program for that size alone: no words of its descriptor, a repeat by a mask where it is a power of 2. `LEAN=1` in the environment: a core without `IMULHU`, products of halves instead. `FMULI=1`: a core with `FMULI rd, rs, rt` (`FMUL`'s word with bit 5 set, 0xC0001020: the product cut to a 16-bit integer as `FMAI` does it; rd an integer register), which takes the place of `FMUL` and `FCVTI`: `cel3d.frag` 33 -> 28. Off unless asked for: no core on a branch has it yet.
- What that is worth, instructions: `cel.frag` 11 (written by hand 12), `celshadow.frag` 20 (by hand 21), `cel3d.frag`, the same with perspective correction, 33. On top of `celshadow.frag`, measured when it had 24:  a linear filter for the colour 115, for the shadow map 58.
- Branches: `BNZ / BZ rs, L, J` (bit 0 of rs; `[41:32]` L, `[42]` L = J, `[57:48]` J, `[58]` J comes next), `JOIN` at the start of every J, one `EXIT` where all threads have met. The threads that go to L run first; 16 levels. A loop is left at L, so that its turns take no levels. `BR`: the core's old word.
- `FADD FSUB FMUL FRCP` have the core's old words (`.32`). Its numbers: 18 bits, to the nearest, even at a tie; subnormal ones are 0; `FRCP` is up to 4.6 units of the last place off. Its comparisons take NaN for a large number, so a comparison with NaN may give anything.
- `FMA rd, rs, rt, #k` = rs * C[k] + rt, `FMAC rd, rs, #k` = rs * C[k] + C[k - 1], `FMAI`: the first as a 16-bit integer that stops at its ends (so a colour is clamped for nothing). C: t[0] .. t[15], c[16] .. c[31]. The core had them; they round twice, the same bits as FMUL and FADD.
- `LDK rd, #k` (operation 19): t[k] for k < 16, else one of 16 numbers that the driver sets for each launch.
- Conversions: `FCVTU` / `FCVTS` (the low 16 bits, without / with sign, to a float), `FCVTI` (a float to 16 bits, toward zero). An integer or a float whose range can be seen from the code (`Range`: masks, shifts, clamp ...) takes 1 (3 with a sign); any other: `UTOF`, `ITOF` 5, `FTOU` 10, `FTOI` 13, `FLOOR` 6 below 2^16 (sin, exp2, textures), else about 20.
- Addresses are made in 16-bit words from the start where they are multiples and addresses that the driver gives (a slot can hold one halved); else a SHR.
- Memory: LD and ST say in two bits (rt of LD, rd of ST) which kind it is: 0 global, 1 shared, 2 the thread's own. The core takes no notice yet, all are plain memory: region 1.

- Registers: where a block needs more than there are, loads wait until what is there has been used (`core32.early`); of several allocations the one that runs the fewest instructions is taken. Loops with a small fixed number of turns are written out, unless the program gets longer than 900 instructions.
- A colour: a texel's channel stays at the top of 16 bits and the last factor, a word of C, is part of the `FMAI` that packs it; a colour that a condition replaces by a constant is replaced when it is packed.
- What that is worth, instructions that a warp of 16 runs: `skin.vert` 406 (631 before), `blur` 313 (410), `toon` 213 (246), 185 with the pictures' sizes given, with `TEX.L` 120.

What a driver does for a launch (`info["slots"]`, `Machine.launch`):

- c[16] .. c[31] = the slots in their order: `("c", byte)` that number of the constant memory; `("num", bits)` this number; `("expr", operation, operands ..)` what is the same for all threads, worked out by the driver (`sim32.tree` does it); `("m", byte, offset)` the word of the memory at the address in that word of the constant memory, plus the offset (a uniform buffer's, read when the launch starts; `Machine.word`); `("sr", name)` the first thread's `wgx` (of the row's first work group), `wgy`, `wgz`, `vertex`, `instance`, `vout`; `("half", byte)`, `("srhalf", "vout")` the same divided by 2; `("const",)`, `("shared",)`, `("private",)` the addresses, in 16-bit words, of a copy of the constant memory, the shared memory (`info["shared"]` bytes a work group), the threads' own memory (`info["frame"]` bytes for each thread that can run at a time: its number is R30 >> 16, plus R31; the address a multiple of 4 * `info["frame"]` bytes, as a mask finds the first of four pixels).
- A buffer or texture anywhere in the 8 MB: its descriptor's address is 0x800000 + the byte address (halved: 0x400000 + half of it), t[11] likewise.
- One launch is one row of work groups (`wgy`, `wgz` are the same for all) or one instance, at most 256 blocks. A thread's number is R29 * threads of a warp (`threads`, known when compiling) + R31; the program makes its work group, `lidx`, `vertex` and `vout` from it. A work group that is not a power of two: at most 256 threads, 4096 threads a launch.
- Pixels: started with 3 registers, so that R2, R3 are x, y; F0, F1 are what the triangle's planes are made for.

| Instructions (static) | full | 138k |
|---|---|---|
| collatz | 29 | 40 |
| groups | 64 | 86 |
| blur | 92 | 215 (loops written out) |
| layout | 84 | 68 |
| triangle | 23 | 28 |
| skin | 374 | 360 |
| toon | 304 | 275 |

The tests run the 138K form too, with the core's 18-bit numbers: every line with a word is encoded, decoded and run from what was decoded. On the circuit: all 157 operations, `collatz`, `blur`, `skin`, `triangle`, `toon` (its pixels' places and results through the memory: there is no rasterizer in that test) and random programs with branches and loops inside each other.

## The constant memory

Bytes, written by the driver before a draw or dispatch:

| | |
|---|---|
| 0 .. 127 | push constants |
| 128, 132, 136 | gl_NumWorkGroups |
| 140, 144 | base vertex, base instance |
| 148 | address of the program's constant arrays (`Shader.data`) |
| 160 .. 191 | addresses of vertex bindings 0 .. 7 |
| 192 on | descriptors, 16 bytes each: address, bytes, width + height << 16 (`info["descriptors"]`: which set and binding is where); at most 52 |

The triangle's constants `t`: 0 .. 2 depth at the reference point, its steps in x and in y; 3 .. 5 the same of 1 / w; then three numbers a scalar input, divided by w beforehand if it is `perspective`, one if it is `flat` (`info["varyings"]`).
`dx`, `dy`: the pixel's distance from the reference point. The vertex's record is in `info["outputs"]`: position first, not divided by w.

## Exactness

- Results of `+ - *` are those of the source; nothing is contracted or reordered (FMA rounds twice). Integer division goes by way of `FRCP` and is corrected twice: no error in 24 million pairs, half of them with F registers that keep 18 bits of the fraction, as today's do, rounded to the nearest; none in 6 million each when every result is rounded toward zero or up; none in 16 million with the 138K core's reciprocal, every fraction of the divisor among them.
- Tested against Python: sqrt, inversesqrt 6e-7, log2 6e-7, exp2 2e-6 (relative), sin and cos 2e-6 (absolute, |x| < 10), atan, asin, acos 3e-6. With 18-bit fractions everything is as inexact as those numbers are (about 4e-6 an operation), which is less than Vulkan asks for without `mediump`.

## Not done

- Order of the instructions: clang's. An order for the pipeline (as `sim/sched.py` and `order.cpp` do for today's core) needs the new core's latencies.
- Uniform buffers: the words that are worth it are among a launch's 16 numbers, the others go through global memory.
- A driver, commands, and everything outside the shaders: clipping, blending, depth formats.
