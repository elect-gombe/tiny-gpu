# The shader compiler for the wide core (tools/shc/wide)

`tools/shc/shc.py --target wide`: for the core with 16-bit integers. All others: [shader-compiler.md](shader-compiler.md).

C++ shaders -> clang -O2 -> LLVM IR -> `tools/shc/wide` -> the wide core's assembly -> `sim/sched.py` -> `sim/sbann.py`.
It needs clang only (Apple's is enough; no LLVM installation). Target: the board build (FPRF = 1, FMA = 1).

```bash
python3 tools/shc/shc.py --target wide shaders/pixel.cpp -f gtoon -v      # assembly, counts to stderr; --ir: clang's output
SHC=1 ... python3 syn/host/run_frame.py                     # a frame with the programs of shaders/*.cpp
python3 tools/shc/test.py wide                              # every operation and the frame's kernels against Python, about a minute
```

## The language

```cpp
#include "tgpu.h"
PIXEL(gtoon)(float x, float y) {                // x, y from the triangle's first vertex; (…, int px, int py): the place on the screen too
    int z = to_int(tri(0) + x * tri(1) + y * tri(2));
    …
    emit(shade(tex(u, v), below(light, THR)), z);
}
KERNEL(copy)() { mem<0, int> s(address); … s[i] … block_id(), thread_id() … }
```

- `int` has 16 bits, `float` is FP32-18 on the core (the low 6 bits are not kept). Templates, structs, lambdas and inline functions cost nothing.
- `mem<region, T> p(address)`: addresses count 16-bit words; `p[i]` with a constant `i` needs no instruction (offsets 0 .. 63).
- The 4 threads of a warp go one way: a branch on `thread_id()` or on a pixel is refused with a message. `c ? a : b`, `min`, `max` and `below` work everywhere.
- `shade(c, light)`: the RGB565 colour `c`, darker where `light < 0` (1/4 of red, 1/4 + 1/8 of green and of blue less): one instruction, SHADE. The parts are fixed in the circuit.
- Accesses of one region keep their order at a store, and regions 0 and 1 count as one: read what is needed first, then write.
- `UNROLL` / `NO_UNROLL` before a loop; clang unrolls short ones by itself. `do … while (--n != 0)` is the cheapest loop: the core compares for equality only.
- Not there: division of integers, `long`, `double`, arrays in memory other than `mem`, recursion, function pointers, FP `==`.

## What the back end does

- `a * tri(k) + b` becomes FMA, FMAC (`b` = `tri(k - 1)`) or FMAI (`to_int` around it). These round twice, so results do not change; nothing else is contracted or reordered.
- Conditions without branches: signs and 0 / 1 factors. Exclusive or, arithmetic shifts, unsigned comparisons: 2 to 4 instructions.
- `opt.py` rewrites integers with what clang does not know about this core (`SHC_OPT=0`: not; `SHC_OPT=slots,sums`: only these):
  an address of region 2 needs no mask (the shared memory has 8192 words); masks made of signs become 0 / 1 factors; numbers that cancel between two sums go; two signs side by side
  in a word take one instruction less; a loop with a known number of turns ends at a pointer's last value; a counter that is only read times 2^n is kept that way.
  The last one relies on the hardware's limit of 8191 slots a run of a kernel (`dmem_sd.sv`): a loop that walks through region 2 may not go on for longer.
- Sums and differences of a kernel are `x 1 + y` and `y (-1) + x` where the frame's constants have 1 and -1 (`port.py` puts them at `frame(14)`, `frame(15)`): a sum has to wait
  while other warps multiply, a multiply does not. The results are the same.
- `sim/sbann.py` keeps an instruction that waits for FP results from coming right after 8 multiplies: the core counts them with 3 bits, so 8 look like none.
- Constants get registers set once a warp (pixels) or before the loop; between equal forms (`x - 6` or `x + 65530`, shift or product) it takes the one whose constant is there already.
- Registers: graph colouring, copies joined. If they run out, constants move into the loop, then the order changes to one with few values alive.
- Of the variants that fit it takes the one `sim/sched.py`'s estimate finds cheapest.
- `frame(k)`: numbers the host writes once a frame. Of the source's own numbers those that save most instructions get the free places, in kernels too (`x * number + y` is one instruction then).
- The order of a pixel shader: a search over orders, each run through a model of 4 warps that share the issue slot (`order.cpp`). `SHC_SEARCH=n`: 4 searches side by side, each with 1000 n runs of the model (8; 1 is quick), never a time, so that a busy computer gives the same program; results are kept in `syn/build`.
- A loop's end is one conditional branch.
- `while (all_differ(j, end))` ends a loop at a position, without a counter beside it: `j` and `end` differ between the threads, the answer must not.
- `if (all_negative(k))` is taken when `k < 0` in all four threads: one comparison and one branch (`BRp`). For work that a warp may leave out because none of its threads needs it.
  A loop with such a branch in it is ordered by `sim/sched.py` only; the search takes loops of one block.
- A kernel's loop: `sim/sched.py` orders it as before, then `sim/order_loop.py` searches on: simulated annealing on a model of the core and its data memory, cycle by cycle, for a
  whole launch of 4 warps (`sim/order_loop.cpp`: which warp issues, the LSUs, the cache's lines and what they drive out, the shared memory and the DMA that fills and empties it, the
  SDRAM's requests). It also moves constants out of the loop where the order leaves a register free. `SCHED_SEARCH=n`: so many runs of the model (compiled programs: 3000; 0: off;
  hand-written ones only when it is set), in 4 threads.
  A pair's record has two slots of the shared memory: a load from either waits until both are filled (`syn/host/dmem_sd.sv`), so that a store into the second one may go
  anywhere after a load from the first. Simulations report a store that comes too early (`ERROR dmem_sd: a store to slot`).
  Answers are kept in `syn/build/shc`.
  A warp 65 or more slots of the shared memory ahead issues no memory instruction (`SMH`, docs/speed.md 42); the model has that too, so orders that let the warps drift apart look as slow as
  they are. For a circuit without it `SMH=0` in the environment makes the search strict: such a circuit stops when a warp gets 128 slots ahead, so only orders are taken that stay within 88
  in 120 made-up launches of 1024 slots, half of them made to push the warps apart. That is a margin, not a proof: no order of a loop bounds the drift by itself. If there is none after 8
  tries, the build fails.
  Orders in which 8 FP instructions of a warp can be in flight before one that waits cost more, because `sim/sbann.py` puts a wait there.
  A loop with an address whose cache lines the model does not know (`copy`) stays as `sim/sched.py` has it.
- `tools/shc/wide/pick.py`: the model does not see everything, so orders it finds equally good are up to 1 % (a frame's kernels) apart in the circuit. This finds several (`SCHED_SEED`), runs the
  frame's kernels with each and keeps the fastest of every loop in `tools/shc/wide/orders.txt`, where `sim/order_loop.py` looks first: an ordinary compile needs no simulator and gives the
  same programs. A loop that is not in the file, because the compiler or the shader changed, is searched as ever; run `pick.py` again then.
- Of the variants with different constants in registers, the best four are compared on that model.
- The same source gives the same program every time, on a busy computer too.
- `SHC_LINES=1`: `; @line,place` after each instruction: the line of the source it comes from (for a function of a header, the line that calls it) and, in a pixel shader, its place before the
  search. The program itself does not change. `sim/sched.py`'s `schedule` returns the same for kernels: the old place of every instruction.

## Against the hand-written programs

`python3 tools/shc/wide/compare.py [-v] [-d DIR]` compiles `shaders/same/*.cpp`, the same computation step by step as the hand-written programs, and compares instructions a loop.
What the shaders in `shaders/` compute differently is not in it (next section).
`SHC=same … run_frame.py` runs these in the circuit, in place of the hand-written programs, for the same frame.

Cycles of a frame (4 warps, SHADE, `CULL=0`; fps at 63 MHz; every frame equals its reference model to the last pixel):

| | 25 s | 85 s |
|---|---|---|
| hand-written | 2,133,824 (29.5) | 1,626,944 (38.7) |
| the same computation, compiled (`SHC=same`) | 2,042,496 (30.8), -4.3 % | 1,578,528 (39.9), -3.0 % |
| `shaders/`, computed differently too (`SHC=1`) | 1,620,624 (38.9), -24.1 % | 1,322,256 (47.6), -18.7 % |
| hand-written, `CULL=1` | 1,655,312 (38.1) | 1,415,696 (44.5) |
| `shaders/`, `CULL=1` | 1,323,840 (47.6) | 1,178,256 (53.5) |

## What the programs in shaders/ do differently from the hand-written ones

Bit-exact to a reference model each, but not to each other: depths and shadows are rounded differently, so a few pixels differ.

- Shadow texel: with `1 / depth` in proportion to the distance (the far plane at infinity) nothing is added first; the map's y does not depend on the pixel's X; the depth from the light is
  one product (`AXIS`, picked by the host for a frame).
- A triangle with its three vertices in the shade is marked by the setup program; its pixels take a way of 17 instructions instead of 34.
- A pair with nothing to draw is not written out. The list's entry is laid out like the record, so some of its words stay where they are.
- With `CULL=1`, and for shadows always, a warp whose four pairs have nothing to draw (turned away, off the screen, or without a pixel's centre in their box) skips the rest of the
  setup (`SKIP` in `shaders/setup.cpp`; `EMPTY=0`: not). Not in the outline's setup: there the search's order is worth more than the skipping.

  | Cycles of a frame, `CULL=1`, `VSORT=128` | 25 s | 85 s |
  |---|---|---|
  | `EMPTY=0` | 1,250,416 (50.4) | 1,105,552 (57.0) |
  | skipped | 1,214,560 (51.9), -2.9 % | 1,078,480 (58.4), -2.4 % |
- Matrices: the third row (depth) is not blended, depth comes from w. Launches are 4 long blocks.
- `CULL=1` (`run_frame.py`, hand-written programs too): triangles seen from behind are left out, as mmd-idf does.

## Finding what costs time

```bash
XPX=-DMON    ... | python3 tools/mon.py      # how busy each unit was, by launch
XPX=-DKTRACE ... ; python3 tools/ktrace.py RUNDIR [d8]      # kernels cycle by cycle; with a program: a line an instruction
XPX=-DITRACE=cycle ... ; python3 tools/itrace.py RUNDIR/itrace.txt     # drawing, 100,000 cycles
XPX=-DQLOG   ... ; python3 tools/quads.py RUNDIR/quads.txt     # which quads are dark, lit, of one colour
```

Simulator builds are kept by content (`sim/memo.py`, `syn/build/cache`): a second run with the same circuit starts at once.
