# Vulkan shaders (tools/spv)

SPIR-V -> C++ (`tocpp.py`, `rt.h`) -> clang -O2 (32-bit target) -> LLVM IR -> `core32.py` -> assembly for a core **with 32-bit integer registers**.

**No circuit runs these programs yet.** The instructions below are an assumption about the next core (138K), written down so that shaders can be compiled and checked now. `sim32.py` runs them: it gives results, not times.
Today's core, `tools/shc` and the MMD shaders are not touched.

```bash
python3 tools/spv/spv.py tools/spv/shaders/collatz.comp.spvasm -v     # assembly; to stderr what a driver needs. --cpp, --ir: the steps between
python3 tools/spv/spv.py shader.spv -s state.json                     # a binary from glslang, dxc ...; what the pipeline knows (below)
python3 tools/spv/test.py                                             # every operation, whole shaders, random programs against Python, for both targets: about 20 s
python3 tools/spv/test_glsl.py                                        # GLSL through a real glslang, the same way: about 40 s; without glslang it says SKIP and tests nothing
```

It needs clang (Apple's is enough) and numpy for the tests. `.spvasm` is the text that `spirv-dis` writes; `spirv.py` assembles it, so the tests need neither glslang nor SPIRV-Tools.
The files in `tools/spv/shaders` are written by hand in the form glslang gives (GLSL in the comments); `quads`, `images` and `scan` are glslang's own output.
`tools/spv/glsl` has 17 shaders in GLSL. `test_glsl.py` puts them through glslang 15.1 for Vulkan 1.0 to 1.3 (one with `-g`), as they come and after `spirv-opt -O`, and through `spirv-dis` and `spirv.py`: 153 modules. They use:
uniform, storage and push constant blocks (std140, std430, both matrix orders, nested structures, `length()`), interface blocks, specialization constants (also for the work group's size), functions with `inout`, structures and samplers as arguments, constant and local arrays indexed at run time,
all loops, `switch`, `discard` and `demote` in functions and loops, `dFdx` ... `fwidthCoarse`, `noperspective`, `flat`, `gl_FragDepth`, `gl_FrontFacing`, separate textures and samplers, arrays of samplers, every lookup in the table below, storage images, `shared` with barriers and atomics, matrix inverses, bit operations, packing.

## What it takes

| | |
|---|---|
| Stages | vertex, fragment, compute; one entry point; specialization constants |
| Types | bool, 32-bit int / uint / float, vectors, matrices, arrays, structs |
| Memory | uniform and storage buffers (offsets, strides, row and column major), push constants, `shared`, private, arrays of descriptors, `buffer.length()` |
| Control flow | everything structured: if, switch with fall-through, loops with break and continue, return anywhere, functions, `discard`, demote; each thread goes its own way |
| Compute | barriers, atomics on buffers and `shared` |
| Numbers | the integer and float operations of the core, bit fields, GLSL.std.450 but `double` and interpolateAt... |
| Images | 2D, one level: `texture`, `textureLod`, `textureGrad`, `textureProj`, `textureOffset`, `textureGather` (with offsets, of a depth comparison), `texelFetch`, `textureQueryLod`, shadow samplers (with the 4 comparisons filtered), an image of an array chosen at run time, samplers as function arguments; storage images rgba8, r32f, r32i, r32ui: load, store, size |
| Fragment | interpolation with perspective, linear, flat; `dFdx`, `dFdy`, `fwidth`; `gl_FragCoord`, `gl_FragDepth`, one colour output (rgba8 or rgb565) |

Refused with a message: 8, 16, 64-bit types, geometry and tessellation, subgroups, cube, 3D, array and multisampled images, mipmaps' levels (all lookups use level 0), several colour outputs, variable pointers, storage images of 16-bit or several floats (rgba16f, rgba32f).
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
| `BARRIER KILL EMIT EXIT` | KILL: the thread writes nothing from here on, but goes on for its quad. EMIT: one place in the program, where all threads have met |

**Branches.** `BNZ R, L, J`: the threads with R != 0 go to L, the others on; they meet again at J (`-`: never). When all go one way it is an ordinary branch. When not, the core puts the two parts on a stack of (place, J, which threads),
runs the upper one until it is at J, then the next. If the entry on top ends at the same J already, it is replaced, so a loop that threads leave one after the other needs one level, not one a turn.
The compiler finds J (the nearest block that every way out goes through); it needs to know nothing else, not even which values differ between threads. The deepest stack in 150 random programs with 3 levels of nesting: 7.

**Discard.** `OpKill` ends a pixel, but its neighbours may still want values from it. Where a difference (`dFdx` ...) can come after it, the pixel therefore goes on: after the outermost loop around the `discard` (it might never leave it otherwise), else after the `if` around it. Where none can, it goes straight to the end.

**What is new against today's core**: 32-bit integer registers and arithmetic, comparisons other than equality and into a register, `CMOV`, the stack of branches, the 32-bit address space with atomics, `QUAD`, wider constants in instructions.
Deliberately not asked for: units for division, square root, sine, logarithm, filtering, wrapping, blending or vertex formats. They cost instructions instead: a 32-bit division about 20, a filtered RGBA lookup about 130.

## The 138K core (`--target 138k`, `k138.py`)

The circuit is built in the branch `tang-console-138k`, in stages. This target writes only what that core will have. `python3 tools/spv/circuit.py` runs compiled operations on that core, simulated (`T138`: its folder, only read): every word of the memory against `sim32.py`; what needs an instruction without a word is left out.

- Registers: R0 .. R28 and F0 .. F31. R29: block, R30: threads of a warp, R31: thread.
- Words of the first stage (`--words` shows them): `[63:32]` number, `[31:28]` 6, `[27:23]` rd, `[22:18]` rs, `[17:13]` rt, `[12]` the number instead of rt, `[11:7]` operation, `[6] [5] [4]` rs, rt, rd is an F register, `[3:0]` wait number.
  Operations 0 .. 18: `ADD SUB AND OR XOR SHL SHR MUL MULHU CMP.eq CMP.lt CMP.ltu CMOV MOV CMPF.eq CMPF.lt CMPF.le LD ST`; the address of LD and ST is rs + number in 16-bit words, 18 bits (the top two: the region), so a byte address is halved first (a SHR for each address and block). CMOV looks at bit 0 of rs: what may be more than 0 or 1 is compared with 0 first. `BITS` is a MOV between the two kinds.
- Split up: `SAR` 3 instructions, `MULHS` 7, `MIN MAX FMIN FMAX` 3, `CMP.ne le leu` and `CMPF.ne nlt nle` 1 or 2 (none more before a branch), `FMA` 2 (rounded twice), "is it a number?" 2 or 3 on integers; `FABS`, `FNEG`: AND, XOR on an F register.
- A number or `c[k]`, `t[k]` as an operand of an FP instruction gets a MOV of its own, once a block.
- No word: atomics, and a `BARRIER` in a work group that does not fill a warp evenly (else it needs no instruction: the group's threads have met). `info["missing"]` lists what a program has of these.
- Pixels need nothing new in the circuit (**run by `sim32.py` only, not on the circuit**):
  - `EMIT rs, rt` / `EMITR` (with the end of the program): the core's old words, colour rgb565, depth 0 .. 65535, the low 16 bits of R registers. `rgba8` is refused.
  - `KILL`: a flag in the program. A discarded pixel's depth becomes 0xFFFF, which never passes new < old. So a pixel at the very far end (1.0) is not drawn either.
  - `QUAD`: the thread stores its value in its own memory (`@p`) and loads its neighbour's from there (threads 0 1 above 2 3). One of the two values of a difference is its own, so `dFdx` is a store and a load, `fwidth` a store and two loads. Values that are on their way at once have places of their own, else one place (4 bytes a thread) does.
  - `TEXEL`: a load from `address + (y * width + x) * 4`: rows one after the other, 32 bits a texel. Row and column are made once a block.
  - `t[k]`: a triangle has 16 numbers. A shader that needs more (`info["tri"]` > 16) finds in `t[15]` the address, in 16-bit words, of the numbers from 15 on; it loads those.
  - `gl_FrontFacing` and `gl_PointCoord` are numbers and planes of the triangle like any input (`info["varyings"]`, `builtin`).
  - Refused: `gl_HelperInvocation`, and a fragment shader that writes to a buffer or an image, since the core does not tell a shader which pixels are outside the triangle.
- Branches: `BNZ / BZ rs, L, J` (bit 0 of rs; `[41:32]` L, `[42]` L = J, `[57:48]` J, `[58]` J comes next), `JOIN` at the start of every J, one `EXIT` where all threads have met. The threads that go to L run first; 16 levels. A loop is left at L, so that its turns take no levels. `BR`: the core's old word.
- `FADD FSUB FMUL FRCP` have the core's old words (`.32`). Its numbers: 18 bits, to the nearest, even at a tie; subnormal ones are 0; `FRCP` is up to 4.6 units of the last place off. Its comparisons take NaN for a large number, so a comparison with NaN may give anything.
- `LDK rd, #k` (operation 19): t[k] for k < 16, else one of 16 numbers that the driver sets for each launch.
- Conversions: `FCVTU` / `FCVTS` (the low 16 bits, without / with sign, to a float), `FCVTI` (a float to 16 bits, toward zero). An integer or a float whose range can be seen from the code (`Range`: masks, shifts, clamp ...) takes 1 (3 with a sign); any other: `UTOF`, `ITOF` 5, `FTOU` 10, `FTOI` 13, `FLOOR` 6 below 2^16 (sin, exp2, textures), else about 20.
- A program has at most 1024 instructions (refused with a message).
- Addresses are made in 16-bit words from the start where they are multiples and addresses that the driver gives (a slot can hold one halved); else a SHR.
- Memory: LD and ST say in two bits (rt of LD, rd of ST) which kind it is: 0 global, 1 shared, 2 the thread's own. The core takes no notice yet, all are plain memory: region 1.
- The coming 23-bit form of addresses (bit 22: a place in the whole memory, not in a region) needs no other program: the driver gives a buffer or an image that is far away as byte address 0x800000 + place. `sim32.Machine(far=...)` runs that form; the tests put textures there half of the time.

What a driver does for a launch (`info["slots"]`, `Machine.launch`):

- c[16] .. c[31] = the slots in their order: `("c", byte)` that number of the constant memory; `("sr", name)` the first thread's `wgx` (of the row's first work group), `wgy`, `wgz`, `vertex`, `instance`, `vout`; `("half", byte)`, `("srhalf", "vout")` the same divided by 2; `("pitch", byte)` a row of the image with that descriptor, in 16-bit words: 2 * width; `("const",)`, `("shared",)`, `("private",)` the addresses, in 16-bit words, of a copy of the constant memory, the shared memory (`info["shared"]` bytes a work group), the threads' own memory (`info["frame"]` bytes for each thread that can run at a time: its number is R30 >> 16, plus R31).
- One launch is one row of work groups (`wgy`, `wgz` are the same for all) or one instance, at most 256 blocks. A thread's number is R29 * threads of a warp (`threads`, known when compiling) + R31; the program makes its work group, `lidx`, `vertex` and `vout` from it. A work group that is not a power of two: at most 256 threads, 4096 threads a launch.
- Pixels: started with 3 registers, so that R2, R3 are x, y; F0, F1 are what the triangle's planes are made for. R30, R31 as for all; the threads' own memory (`info["frame"]`) is needed for differences too.

| Instructions (static) | full | 138k |
|---|---|---|
| collatz | 29 | 40 |
| groups | 64 | 87 |
| blur | 92 | 114 |
| layout | 84 | 68 |
| triangle | 23 | 28 |
| skin | 378 | 366 |
| toon | 277 | 405 |
| quads | 110 | 157 |
| images | 335 | 448 |
| scan | 142 | 181 |

(clang 18; Apple's gives a few more or less.) toon, 138k: 419 before, with 23 that had no word; now all 405 have one. What replaces the units that the core does not have, static, 138k:

| | instructions | loads + stores |
|---|---|---|
| `TEXEL`, one alone | 7 | 1 |
| `TEXEL`, four of a filtered lookup | 16 | 4 |
| `texture`, filtered, rgba8, with everything | 143 | 4 |
| differences: once a program | 5, and 3 for x, 3 for y | |
| differences: a value | 1, and 1 for each neighbour | 1 + 1 for each |
| toon: 8 `TEXEL` | 32 | 8 |
| toon: `fwidth` (4 `QUAD`) | 14 | 3 |
| toon: 10 of the triangle's 25 numbers | 12 | 10 |
| toon: `tint[id]` | | 3 |

A pixel of toon makes 23 loads and 1 store if it takes every branch (9 of the loads are the shadow's planes). The program first needs a value that is still on its way 12 times: the loads are not brought together yet, see "Not done".

The tests run the 138K form too, with the core's 18-bit numbers: every line with a word is encoded, decoded and run from what was decoded. On the circuit: all 157 operations, `collatz`, `blur`, `skin`, `triangle` and random programs with branches and loops inside each other. `circuit.py` takes `images` and `scan` too now (textures and shared memory); that has not been run yet.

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

- Order of the instructions: clang's. Bringing the loads of a block together would save waits where the core has several under way. An order for the pipeline (as `sim/sched.py` and `order.cpp` do for today's core) needs the new core's latencies.
- Uniform buffers go through global memory; small ones could be put into the constant memory by the driver.
- A driver, commands, and everything outside the shaders: clipping, blending, depth formats.
