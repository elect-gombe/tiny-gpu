# Shader compiler (tools/shc)

One command for all shaders: C++ or Vulkan's SPIR-V in, the core's assembly out.

| | C++ (`tgpu.h`) | SPIR-V |
|---|---|---|
| to C++ | - | `spv.py`, `tocpp.py`, `rt.h` |
| clang -O2, reading its LLVM IR | `clang.py`, `llir.py` | the same |
| what the language's functions are | `cpp.py` | `core32.py` |
| which instructions | `core32.py` (`Select`), `k138.py` (`legal`), `bits.py` | the same |
| registers, branches | `core32.py` (`Alloc`) | the same |
| their order | `order.py` | the same with `--order`, else the board's `sim/sched32.py` |
| words, the model for tests | `k138.py`, `sim32.py` (it runs in `sim32.cpp`) | the same |

```bash
python3 tools/shc/shc.py shaders/toon.cpp -f toon_vs -o toon_vs.s -v       # C++; counts to stderr. --ir: clang's output, --no-order: without the search, -D X=1
python3 tools/shc/shc.py shader.spv -s state.json -o shader.s -v           # SPIR-V (or .spvasm); to stderr what a driver needs. --cpp: the step between
python3 tools/shc/shc.py --target wide shaders/pixel.cpp -f gtoon          # C++ for the older core with 16-bit integers
python3 tools/shc/test.py [cpp programs spv wide]                          # all tests, side by side
```

| | |
|---|---|
| this page | the C++ language, what is done with it, the search for the order |
| [vulkan-shaders.md](vulkan-shaders.md) | SPIR-V: what is supported, what a driver has to do |
| [fast-shaders.md](fast-shaders.md) | what makes a shader short, for both |
| [shader-compiler-wide.md](shader-compiler-wide.md) | the core with 16-bit integers: `tools/shc/wide` |

- **Which instructions** is decided in one place for both languages: `core32.Select` translates clang's output one by one, `k138.legal` turns that into what the core has and joins it (FMA, addresses, equal results), `bits.py` drops what nobody reads. A rule added there serves both.
  Different by nature, and marked `raw` in `k138.py`: a C++ shader says itself what lies in `C[16 ..]` and gives addresses in 16-bit words. For SPIR-V the compiler chooses the launch's numbers, cuts matrices and textures up and moves factors through them (`pixels`, `packed`, `scaled`, `signs`, `unneeded`).
- What that changed: no program of either language got longer. SPIR-V's took over what only C++ had: `blur` 211 -> 203 instructions, `collatz` 39 -> 33, `skin` 403 -> 397, `palette64` 197 -> 193. The toon demo's programs in C++ have as many as before.
- It also mended an error of the C++ side: `switch` with a `case 0` branched on the number itself, but `BNZ` and `BZ` look at bit 0 only, so 2 or 4 went the way of 0. No shader in this repository has a `switch` left after clang. `test_cpp.py` has three such programs now.
- The wide core has another instruction set and 16-bit registers: its back end shares `irread.py` only. It is there for `syn/host/run_frame.py SHC=1`.
- SPIR-V programs keep their order unless `--order` is given, because the boards' `sim/sched32.py` orders them. `--order` refuses programs with ATOM, VOTE or BRALL. What it gains in cycles has not been measured.
- `tools/spv` is a link to `tools/shc`, for scripts that import from there. `spv.py`, `cpp.py` have no command of their own any more.

It needs clang (Apple's is enough) and Python with numpy. `sim32.cpp` and `order.cpp` are built into `syn/build/shc` when first used (`CXX` names another compiler).

`sim32.cpp` runs a few million warp instructions a second; the Python it replaced ran some 40,000 to 70,000. Both gave the same memories, counts and outputs on 2,638 runs of the tests.

Scripts that replaced `sim32.Warp.space` to map addresses give `Machine` the places instead: `flat=True` and `window`. The toon demo's `toonmodel.py` has such a replacement: `tools/shc/20k/sim32-cpp.patch` (checked on a small program, not on the demo's frame).

# C++ shaders

For the core with 32-bit integers (`I32 = 1`): 64-bit instructions, every thread its own way. The language is the wide core's but for `int`, which has 32 bits here.

The order is final: `gpuasm.header` takes the program as it is and sets the wait fields (where it can order programs by `sim/sched32.py`, as the toon demo has it: with that switched off).

## The language

`tools/shc/tgpu.h` has all of it, with a comment each.

```cpp
#include "tgpu.h"
PIXEL(name)(float x, float y) { … emit(colour, depth); }      // x, y from the triangle's first vertex; (…, int px, int py): the place on the screen too
KERNEL(name)() { mem<2, float> r(index() * 32); ring<int> out(framei(15) + index() * 8); … r.as<int>().done(12, 0x20000); }
```

- `int` has 32 bits, `float` is FP32-18 on the core (the low 6 bits are not kept). Templates, structs, lambdas and inline functions cost nothing. Threads may go different ways: `if`, `switch` and loops work on anything.
- `mem<region, T> p(address)`: addresses count 16-bit halves and are even; `p[i]` with a constant `i` needs no instruction. `ring<T>` is the vertex memory, `sdram(word)` an address in the whole SDRAM.
  Accesses of the shared memory (`mem<2>`), the vertex memory and the rest may pass each other; `done(i, v)` is a store that stays behind all others.
- `tri(k)`, `frame(k)`: numbers of the triangle and of the launch. A product with one of them and a sum after it are one instruction.
- `keep(a)`: `a`, but clang does not see through it. For places where it would make two copies of the code.
- `all_negative(a)`: a branch of the whole warp.
- `FAST` first in a function or a `{ }`: sums and products of floats there may be taken in another order, `a / c` may share `1 / c`. `--fast` allows it in the whole file but where the source says `EXACT`.
  Off by default. Put `EXACT` where neighbours have to agree: the corners' places, which side is seen.
- Not there: division of integers, `double`, arrays in memory other than `mem`, 16-bit elements, recursion, function pointers.

## What the back end does

- Results are bit-exact to the source (but where `FAST` or `--fast` allows more: both ways are compiled and the shorter one is taken with `--fast`): products and sums become FMA, FMAC, FMAI or FMULI, which round like the two instructions; nothing is reassociated.
- Only the bits of a number that somebody reads are made right: masks, shifts and sign extensions that change no such bit fall away. FCVTI's and TEX's upper halves are known to be 0.
- A condition is kept as it is cheapest: as its opposite, or as bit 0 of a number.
- Copies at the end of a block go to where they cost least; each program is compiled in a few ways (C++ 8, SPIR-V 4: copies before the branch, a number once for the whole program or in every block that wants it) and the one with the fewest instructions (those in loops count more) is taken.

## The order of the instructions

`order.py` searches every block's order by simulated annealing on a model of the core (`order.cpp`): 4 warps, the issue rules, the write ports, the instruction buffers, the queue of the memory unit.
The search only takes orders that fit the registers. The same source gives the same program each time; answers are kept in `syn/build/shc`.

| environment | |
|---|---|
| `SHC_SEARCH=n` | runs of the model a program, default 6000 (the toon demo's three programs: about 5 s), 0: no search |
| `SHC_SEED=n` | another search. Vertices came out up to 2.3 % apart, the setup 1.6 % |
| `ORDER_MEM=…` | the memories' cycles in the model |

`order.assembly(text, cpp.NREG)` orders a program that was written elsewhere.

### What the shared memory taught the model

Vertex programs of nearly the same estimate took 18,400 or 23,000 cycles. The traces show why: four threads' loads from the shared memory take 2 cycles when the lanes are answered as (0, 2) (1, 3) and 4 as (0, 1) (2, 3),
because with one slot a thread the bank is lane / 2 (`PAIRS`). Which one it is depends on the lane that was answered last. After a store it is always 4, and it goes back to 2 only when a load has had to wait for its
slot to be filled. So a program that is a little ahead of the DMA is slower than one that waits for it. The model has this, the DMA and the one idle cycle between two accesses;
the last choice among the orders found is made with them. With two slots a thread (the setup) the loads take 2 cycles always.

The model is still a model: over 108 orders of the vertex program, many of them made worse on purpose, a straight line from its estimate to the circuit's cycles is right within about 4 % (standard deviation), and it does not know which of two good orders is better.

## Against the other programs

The toon demo's programs: vertices and pixels written by hand, the setup compiled from SPIR-V. `shaders/toon.cpp` computes the same step by step; the demo runs what shc makes of it (docs/toon-20k.md). Instructions, and what a warp runs of them:

| | there | shc |
|---|---|---|
| vertices (by hand) | 56 | **54** |
| setup (from SPIR-V) | 415, runs 355.1 | **412**, runs 352.8 |
| pixels (by hand) | 11 | 11 |
| the first vertices (by hand, `shaders/toon_first.cpp`) | 62 | **56** |
| the first setup (by hand) | 431, runs 378.0 | **421**, runs 371.4 |

The cycles in this section were measured before the two languages shared the choice of instructions; the counts are the same since, and the model's estimate of the setup's blocks differs by less than 0.1 %.

Cycles on the simulated circuit (Verilator), four launches of an MMD model's frame, two of vertices and two of setup. All results are the same word by word.
"Kept order": the best one of a long search on the circuit itself, with these very launches, as that demo has it. shc's orders come from the model alone.

| | vertices | setup |
|---|---|---|
| there, kept order | 19,706 | 57,544 |
| there, ordered by this search (5 seeds) | 22,084 .. 23,882 | 56,459 .. 57,439 |
| shc (5 seeds) | **19,052 .. 19,491** | **55,659 .. 56,557** |

(The programs there call every memory `@g`, so a search may move their accesses less. That is part of the difference in the second row.)

Whole frames, display running, 0 pixels differ from the model of the drawing in each:

| cycles | there, kept order | shc | |
|---|---|---|---|
| frame 40: vertices and setup | 265,488 | 259,440 | -2.3 % |
| frame 40: drawing | 595,440 | 595,872 | +0.1 % |
| frame 40: all | 860,928 | 855,312 | -0.7 % |
| frame 100: vertices and setup | 254,256 | 248,928 | -2.1 % |
| frame 100: drawing | 496,656 | 493,344 | -0.7 % |
| frame 100: all | 750,912 | 742,272 | -1.2 % |

The pixel program has the same 11 instructions in another order; the drawing's difference goes both ways.

## What is left

Counted in the circuit's traces of the four launches above, and on two frames of the model with all its triangles drawn (vertices and setup about a third of such a frame; more in larger models).

- An instruction is issued in 70 % of the cycles. Waiting for the queue of the memories takes 9 to 15 %, for instructions 8 to 9 %, the multipliers' pace 2 to 5 %, the last records' way out 6 to 7 % of a setup launch.
- With a perfect order the setup could be about 22 % shorter and the vertices 14 %. Fewer instructions do not get below that: the shared memory's DMA needs as long for its inputs and records.
- **Orders chosen in the circuit**: moves kept because one launch got faster (-3.6 %) made another one slower (+1.5 %). Over whole frames 8 seeds' vertices and setup are within 0.3 % (standard deviation),
  and the best of one frame is 0.4 to 0.6 % better than the default seed in most others, 0.4 % worse in one. So there is no tool for it here.
- **A model of the whole program** with its branches, warps on different ways, all blocks searched together: 2.5 % slower than block by block with as many runs, 1.4 % with 10 times as many.
- **`--fast`**: the setup has 408 instructions instead of 412 (the outline's slopes), vertices and pixels stay. 0 pixels differ in two frames, the frames are 0.03 and 0.1 % shorter. Only the outlines' depth slopes change.
- **Leaving work out by a branch**: all lights of a warp's pairs on one side (their slopes could be 0): 22 to 25 % of the warps, 15 instructions saved there, 6 for the question in all: nothing is gained.
  Pairs whose second triangle is not drawn: 13 % of the threads, but only 3 to 4 % of the warps have four such. A texture place that is the same all over: under 1 %.
- **One body for the front and the outline**: only 1 warp in 7 to 10 runs both; what they would share costs the others more.

## clang's versions

What clang leaves differs from version to version: Apple's clang 21 keeps some comparisons of `lo16(x)` as 16-bit ones, which stopped the compiler. `core32.Select` clears what lies above a narrow number's bits, in constants too; `test_cpp.py` writes such comparisons into clang's output itself, so it does not depend on the version.

The toon demo itself (`syn/host/mcu/demos/toon.c`, not in this branch, nor is `docs/toon-20k.md`) does not link with ESP-IDF's GCC 13.2: `= {0}` for two arrays becomes a call of `memset`. `tools/shc/20k/toon-memset.patch`, against e86fb4f, uses the file's own `zero()`.

## Not done

- Nothing here has run on the board yet.
- `opt.py`, `port.py`, `pick.py` and `orders.txt` (`tools/shc/wide`) are not used here. Most of `opt.py`'s work is done by the readers' bits now.
- `shaders/pixel.cpp` (that branch's pixel shaders) compiles, but has not been drawn with on this build. FMULI, which some of its programs may use, was not part of the circuit runs above.
- `frame(k)` places for the compiler's own numbers are only used when `--slots` names them.
- The model takes each block for itself; what comes before and after it, and threads that go different ways, are not in it.
