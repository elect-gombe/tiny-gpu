# Shader compiler (tools/shc)

C++ shaders -> clang -O2 -> LLVM IR -> `tools/shc` -> the wide core's assembly -> `sim/sched.py` -> `sim/sbann.py`.
It needs clang only (Apple's is enough; no LLVM installation). Target: the board build (FPRF = 1, FMA = 1).

```bash
python3 tools/shc/shc.py shaders/pixel.cpp -f gtoon -v      # assembly, counts to stderr; --ir: clang's output
SHC=1 ... python3 syn/host/run_frame.py                     # a frame with the programs of shaders/*.cpp
python3 tools/shc/test.py                                   # every operation against Python, about 5 s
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
- Accesses of one region keep their order at a store, and regions 0 and 1 count as one: read what is needed first, then write.
- `UNROLL` / `NO_UNROLL` before a loop; clang unrolls short ones by itself. `do … while (--n != 0)` is the cheapest loop: the core compares for equality only.
- Not there: division of integers, `long`, `double`, arrays in memory other than `mem`, recursion, function pointers, FP `==`.

## What the back end does

- `a * tri(k) + b` becomes FMA, FMAC (`b` = `tri(k - 1)`) or FMAI (`to_int` around it). These round twice, so results do not change; nothing else is contracted or reordered.
- Conditions without branches: signs and 0 / 1 factors. Exclusive or, arithmetic shifts, unsigned comparisons: 2 to 4 instructions.
- Constants get registers set once a warp (pixels) or before the loop; between equal forms (`x - 6` or `x + 65530`, shift or product) it takes the one whose constant is there already.
- Registers: graph colouring, copies joined. If they run out, constants move into the loop, then the order changes to one with few values alive.
- Of the variants that fit it takes the one `sim/sched.py`'s estimate finds cheapest.
